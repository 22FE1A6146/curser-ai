import json
import os

from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from urllib import error, request

from .forms import SignupForm
from .models import ChatMessage, ChatSession


def _post_json(url: str, payload: dict, headers: dict, timeout: int = 120) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=data,
        headers=headers,
        method="POST",
    )
    with request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def call_gemini(query):
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return "Gemini API key missing. Set GEMINI_API_KEY."
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{gemini_model}:generateContent?key={api_key}"
    )
    payload = {"contents": [{"parts": [{"text": query}]}]}
    try:
        data = _post_json(
            url,
            payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            },
        )
        return (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
            or "Gemini returned an empty response."
        )
    except error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = ""
        return f"Gemini ({gemini_model}) HTTP {e.code}: {body or str(e)}"
    except Exception:
        return "Gemini request failed."


def _call_groq(query, model_name):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return "Groq API key missing. Set GROQ_API_KEY."
    url = "https://api.groq.com/openai/v1/chat/completions"
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": query}],
        "temperature": 0.4,
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    }
    try:
        data = _post_json(url, payload, headers=headers)
        return (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
            or f"{model_name} returned an empty response."
        )
    except error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = ""
        return f"{model_name} HTTP {e.code}: {body or str(e)}"
    except Exception:
        return f"{model_name} request failed."


def call_groq_llama(query):
    return _call_groq(query, "llama-3.1-8b-instant")


def call_groq_deepseek(query):
    return _call_groq(query, "deepseek-r1-distill-llama-70b")


def _looks_like_error(text):
    if not text:
        return True
    lowered = text.lower()
    error_markers = [
        "http ",
        "request failed",
        "api key missing",
        "forbidden",
        "not found",
        "error code",
        "rate limit",
        "unauthorized",
        "invalid",
        "quota",
    ]
    return any(marker in lowered for marker in error_markers)


def get_best_response(query, mode):
    selected_mode = (mode or "smart").lower()

    if selected_mode == "gemini":
        return call_gemini(query)
    if selected_mode == "groq":
        return call_groq_llama(query)
    if selected_mode == "deepseek":
        return call_groq_deepseek(query)

    if selected_mode == "smart":
        gemini_response = call_gemini(query)
        groq_response = call_groq_llama(query)
        valid_answers = []
        if not _looks_like_error(gemini_response):
            valid_answers.append(gemini_response)
        if not _looks_like_error(groq_response):
            valid_answers.append(groq_response)

        if len(valid_answers) == 2:
            judge_prompt = (
                "Here are multiple answers:\n"
                f"1. {valid_answers[0]}\n"
                f"2. {valid_answers[1]}\n\n"
                "Combine them and give the best final answer."
            )
            judged = call_groq_llama(judge_prompt)
            if not _looks_like_error(judged):
                return judged
        if len(valid_answers) == 1:
            return valid_answers[0]

        return (
            "All providers failed in smart mode. "
            f"Gemini: {gemini_response} | Groq: {groq_response}"
        )

    if selected_mode == "consensus":
        gemini_response = call_gemini(query)
        groq_response = call_groq_llama(query)
        deepseek_response = call_groq_deepseek(query)
        valid_answers = []
        if not _looks_like_error(gemini_response):
            valid_answers.append(gemini_response)
        if not _looks_like_error(groq_response):
            valid_answers.append(groq_response)
        if not _looks_like_error(deepseek_response):
            valid_answers.append(deepseek_response)

        if len(valid_answers) >= 2:
            numbered = "\n".join(
                [f"{idx + 1}. {value}" for idx, value in enumerate(valid_answers)]
            )
            judge_prompt = (
                "Here are multiple answers:\n"
                f"{numbered}\n\n"
                "Combine them and give the best final answer."
            )
            judged = call_groq_llama(judge_prompt)
            if not _looks_like_error(judged):
                return judged
        if len(valid_answers) == 1:
            return valid_answers[0]

        return (
            "All providers failed in consensus mode. "
            f"Gemini: {gemini_response} | Groq: {groq_response} | DeepSeek: {deepseek_response}"
        )

    return call_groq_llama(query)


def _make_title(first_message: str) -> str:
    compact = " ".join(first_message.split())
    return compact[:60] + ("..." if len(compact) > 60 else "")


@login_required
def chat_home(request):
    latest_session = ChatSession.objects.filter(user=request.user).first()
    if latest_session:
        return redirect("chat_session", session_id=latest_session.id)
    return redirect("new_chat")


@login_required
def new_chat(request):
    session = ChatSession.objects.create(user=request.user, title="New Chat")
    return redirect("chat_session", session_id=session.id)


@login_required
def chat_session(request, session_id):
    current_session = get_object_or_404(ChatSession, id=session_id, user=request.user)

    if request.method == "POST":
        is_json = request.headers.get("Content-Type", "").startswith("application/json")
        if is_json:
            try:
                body = json.loads(request.body.decode("utf-8")) if request.body else {}
            except json.JSONDecodeError:
                body = {}
            user_message = body.get("message", "").strip()
            mode = body.get("mode", "smart")
        else:
            user_message = request.POST.get("message", "").strip()
            mode = request.POST.get("mode", "smart")

        if user_message:
            recent_messages = list(current_session.messages.order_by("-timestamp")[:10])[::-1]
            conversation_lines = []
            for msg in recent_messages:
                conversation_lines.append(f"User: {msg.user_message}")
                conversation_lines.append(f"Assistant: {msg.bot_response}")
            conversation_text = "\n".join(conversation_lines)

            prompt = (
                "Conversation:\n"
                f"{conversation_text}\n\n"
                f"User: {user_message}\n"
                "Answer:"
            )
            bot_response = get_best_response(prompt, mode)
            created_message = ChatMessage.objects.create(
                session=current_session,
                user_message=user_message,
                bot_response=bot_response,
            )
            if current_session.title == "New Chat":
                current_session.title = _make_title(user_message)
                current_session.save(update_fields=["title"])
            if is_json:
                return JsonResponse(
                    {
                        "ok": True,
                        "user_message": created_message.user_message,
                        "bot_response": created_message.bot_response,
                        "session_title": current_session.title,
                        "mode": mode,
                    }
                )

        if is_json:
            return JsonResponse({"ok": False, "error": "Message cannot be empty."}, status=400)
        return redirect("chat_session", session_id=current_session.id)

    sessions = ChatSession.objects.filter(user=request.user)
    messages = current_session.messages.all()
    return render(
        request,
        "chat.html",
        {
            "sessions": sessions,
            "current_session": current_session,
            "messages": messages,
            "selected_mode": "smart",
        },
    )


def signup(request):
    if request.method == "POST":
        form = SignupForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("login")
    else:
        form = SignupForm()

    return render(request, "signup.html", {"form": form})

