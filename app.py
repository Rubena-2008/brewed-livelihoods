"""
Brewed: verification-first, double-opt-in coffee-chat matching.
Theme: Livelihoods & Small Business (India).

Backend = Flask. All data (profiles, swipes, matches, briefs) is saved in
data/brewed_state.json so it survives restarts while you demo.

No API key is needed. If OPENAI_API_KEY is set, Coffee Briefs are drafted by
an AI model; if it is missing (or the call fails), a local rule-based
generator is used. Everything works either way.
"""
import copy
import json
import os
import threading
import urllib.request
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request

# ---------------------------------------------------------------- setup ----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
STATE_FILE = os.path.join(DATA_DIR, "brewed_state.json")
LOCK = threading.Lock()  # prevents two requests writing the file at once
API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()  # optional

app = Flask(__name__)

# Choices shown in the Create Profile form (the server validates against them)
INTENTS = [
    "15-Min Growth / Marketing Chat",
    "Internship & Livelihood Chat",
    "Local Seller Collab",
    "Creator Collab",
    "Founder / Operator Advice",
]
CATEGORIES = [
    "Small Business",
    "Freelancer / Creator",
    "Early-Career Talent",
    "Student",
    "Founder / Operator",
]
CITIES = ["Delhi NCR", "Bengaluru", "Mumbai", "Other India"]
EMOJI_BY_CATEGORY = {
    "Small Business": "🧵",
    "Freelancer / Creator": "🎨",
    "Early-Career Talent": "🚀",
    "Student": "🎓",
    "Founder / Operator": "🍱",
}

# ------------------------------------------------------- sample profiles ----
# demo_opt_in=True means this person "opts in" when you send a coffee intro,
# which creates a mutual match. False = intro stays "waiting for reply".
SEED_PROFILES = [
    {
        "id": "p_meera", "name": "Meera Kapoor", "role": "Owner, Threadline Handloom (Lajpat Nagar)",
        "category": "Small Business", "city": "Delhi NCR",
        "verification": "Team-Vetted · Small Business",
        "intents": ["Local Seller Collab", "15-Min Growth / Marketing Chat"],
        "goals": ["instagram sales", "festive packaging", "local seller collab"],
        "vibe": "Third-generation weaver's daughter selling sarees and dupattas. Chai over coffee, "
                "honestly, but I will happily meet for a filter coffee if you know Instagram reels.",
        "starter": "What is one thing that doubled your sales that nobody told you about?",
        "emoji": "🧵", "color": "#c8793a", "demo_opt_in": True,
        "auto_reply": "Haan, let's do it! I can do Saturday morning near Lajpat Nagar.",
    },
    {
        "id": "p_arjun", "name": "Arjun Rao", "role": "Freelance UI/UX Designer",
        "category": "Freelancer / Creator", "city": "Bengaluru",
        "verification": "Verified Builder · Bengaluru",
        "intents": ["15-Min Growth / Marketing Chat", "Creator Collab"],
        "goals": ["retainer clients", "pricing", "instagram sales"],
        "vibe": "Six years of design work, tired of one-off gigs. Looking for small brands who want "
                "monthly design help, and for freelancers who have cracked pricing.",
        "starter": "How do you price a project when the client says their budget is 'flexible'?",
        "emoji": "🎨", "color": "#6b7fd7", "demo_opt_in": True,
        "auto_reply": "Sounds good. A quick call this week works. Evenings are best for me.",
    },
    {
        "id": "p_sana", "name": "Sana Sheikh", "role": "Final-year B.Com student, Mithibai College",
        "category": "Student", "city": "Mumbai",
        "verification": "Verified Student · Mumbai",
        "intents": ["Internship & Livelihood Chat"],
        "goals": ["finance internship", "resume feedback", "pricing"],
        "vibe": "First in my family at college. Want to learn how small businesses handle accounts "
                "and GST, and I'm looking for a real internship, not a certificate mill.",
        "starter": "What did your first paid job teach you that college didn't?",
        "emoji": "🎓", "color": "#3f9d7a", "demo_opt_in": True,
        "auto_reply": "Thank you for the intro! Happy to chat on a call after my classes.",
    },
    {
        "id": "p_rohit", "name": "Rohit Verma", "role": "Founder, Tiffin Tales Cloud Kitchen (HSR Layout)",
        "category": "Founder / Operator", "city": "Bengaluru",
        "verification": "Team-Vetted · Small Business",
        "intents": ["15-Min Growth / Marketing Chat", "Founder / Operator Advice"],
        "goals": ["repeat orders", "delivery app margins", "instagram sales"],
        "vibe": "Running a 2-year-old cloud kitchen. Aggregator commissions are eating my margin. "
                "Want to talk direct ordering, WhatsApp catalogues and loyalty ideas.",
        "starter": "If you had Rs 10,000 for marketing this month, where would it go?",
        "emoji": "🍱", "color": "#d1583f", "demo_opt_in": False,
        "auto_reply": "",
    },
    {
        "id": "p_ananya", "name": "Ananya Iyer", "role": "Podcast Host & Video Editor",
        "category": "Freelancer / Creator", "city": "Delhi NCR",
        "verification": "Verified Builder · Delhi NCR",
        "intents": ["Creator Collab", "Local Seller Collab", "15-Min Growth / Marketing Chat"],
        "goals": ["local seller collab", "retainer clients", "brand stories"],
        "vibe": "I make short video stories for small brands in Noida and Gurugram. I'd love to "
                "swap ideas with shop owners and other creators over coffee.",
        "starter": "Which small brand's story do you think deserves way more attention?",
        "emoji": "🎙️", "color": "#a24fb3", "demo_opt_in": True,
        "auto_reply": "Yes! Let's meet at a café in Noida Sector 18. Public place, 15 minutes.",
    },
]


# ------------------------------------------------------ storage helpers ----
def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_state():
    """A fresh app state with the sample profiles loaded."""
    return {
        "me": None,
        "profiles": copy.deepcopy(SEED_PROFILES),
        "swipes": [],    # {profile_id, direction, intro_note, status, created}
        "matches": [],   # {id, profile_id, intro_note, reply, created, brief}
        "reports": [],   # {profile_id, reason, reported, created}
    }


def save_state(state):
    """Write JSON safely: write a temp file, then swap it in."""
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def load_state():
    """Read the JSON file; create it (or repair it) if needed."""
    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
            for key, value in default_state().items():  # fill any missing keys
                state.setdefault(key, value)
            return state
        except (json.JSONDecodeError, OSError):
            pass  # broken file -> start fresh below
    state = default_state()
    save_state(state)
    return state


def clean_text(value, limit):
    """Trim whitespace and cap the length of user text."""
    return str(value or "").strip()[:limit]


def find_profile(state, profile_id):
    if state["me"] and state["me"]["id"] == profile_id:
        return state["me"]
    return next((p for p in state["profiles"] if p["id"] == profile_id), None)


def public_state(state):
    """Shape the data the browser needs (deck, matches, pending intros)."""
    swiped = {s["profile_id"] for s in state["swipes"]}
    matches = []
    for m in state["matches"]:
        profile = find_profile(state, m["profile_id"])
        if profile:
            matches.append({**m, "profile": profile})
    pending = []
    for s in state["swipes"]:
        if s["direction"] == "right" and s["status"] == "pending":
            profile = find_profile(state, s["profile_id"])
            if profile:
                pending.append({**s, "profile": profile})
    return {
        "key_set": bool(API_KEY),
        "me": state["me"],
        "deck": [p for p in state["profiles"] if p["id"] not in swiped],
        "matches": matches[::-1],
        "pending": pending[::-1],
        "options": {"intents": INTENTS, "categories": CATEGORIES, "cities": CITIES},
    }


# ------------------------------------------------------- coffee brief -----
def local_brief(me, other, intro_note):
    """Rule-based Post-Match Coffee Brief (works with no API key)."""
    first = other["name"].split()[0]
    my_goals, their_goals = me.get("goals", []), other.get("goals", [])
    shared_intents = [i for i in me["intents"] if i in other["intents"]]
    shared_words = sorted({g.lower() for g in my_goals} & {g.lower() for g in their_goals})

    goals = [f"Both want a chat about: {i}" for i in shared_intents]
    goals += [f"Common goal: {g}" for g in shared_words]
    if their_goals:
        goals.append(f"You can learn from {first} about {their_goals[0]}")
    if my_goals:
        goals.append(f"{first} can hear your view on {my_goals[0]}")
    goals = list(dict.fromkeys(goals))[:5]  # remove duplicates, keep order

    their_goal = their_goals[0] if their_goals else "growing your work"
    my_goal = my_goals[0] if my_goals else "my next step"
    starters = [
        f"{first}'s favourite opener: {other.get('starter') or 'What are you building right now?'}",
        f"What is one thing about {their_goal} you wish someone had told you a year ago?",
        f"I'm working on {my_goal}. What would you try first?",
        "What is one small thing we could help each other with this month?",
    ]
    if me.get("starter"):
        starters.insert(1, f"Your own opener to try: {me['starter']}")

    same_city = me["city"] == other["city"] and me["city"] != "Other India"
    if same_city:
        chat_format = "☕ Café meetup (15 minutes)"
        reason = (f"You are both in {me['city']}. Pick a busy, public café, keep it to "
                  "15 minutes, and tell a friend where you are going.")
    else:
        chat_format = "📞 Quick video or voice call (15 minutes)"
        reason = (f"You are in different cities ({me['city']} / {other['city']}), "
                  "so a short call is the easiest way to start.")
    return {
        "source": "local",
        "shared_goals": goals,
        "conversation_starters": starters[:5],
        "format": chat_format,
        "format_reason": reason,
        "agenda": ["0-3 min: who you are and what you do",
                   "3-10 min: one real challenge each, discussed honestly",
                   "10-13 min: one specific ask or offer each",
                   "13-15 min: decide a follow-up (or a polite goodbye)"],
        "safety_note": "Meet only in public places, keep chats professional, and use "
                       "Report / Unmatch any time you feel uncomfortable.",
    }


def ai_brief(me, other, intro_note):
    """Optional AI brief. Returns None on ANY problem so we fall back to local."""
    if not API_KEY:
        return None
    try:
        prompt = (
            "Write a Post-Match Coffee Brief for two people in India meeting for a 15-minute "
            "coffee chat about livelihoods or small business. Reply ONLY with JSON having keys: "
            "shared_goals (list of 3-5 short strings), conversation_starters (list of 4 short "
            "strings), format (string), format_reason (string), agenda (list of 4 strings).\n"
            f"Person A: {json.dumps(me, ensure_ascii=False)}\n"
            f"Person B: {json.dumps(other, ensure_ascii=False)}\n"
            f"Intro note from A: {intro_note}"
        )
        payload = json.dumps({
            "model": "gpt-4o-mini",
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions", data=payload,
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + API_KEY})
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        data = json.loads(body["choices"][0]["message"]["content"])
        for key in ("shared_goals", "conversation_starters", "agenda"):
            if not isinstance(data.get(key), list) or not data[key]:
                return None
        if not isinstance(data.get("format"), str):
            return None
        data["source"] = "ai"
        return data
    except Exception:
        return None


def make_brief(me, other, intro_note):
    base = local_brief(me, other, intro_note)
    ai = ai_brief(me, other, intro_note)
    if ai:
        base.update({k: ai[k] for k in ai if k in base or k == "source"})
    return base


# ------------------------------------------------------------- routes ------
@app.get("/")
def index():
    return render_template("index.html", key_set=bool(API_KEY))


@app.get("/api/state")
def get_state():
    with LOCK:
        return jsonify(public_state(load_state()))


@app.post("/api/profile")
def save_profile():
    data = request.get_json(silent=True) or {}
    name = clean_text(data.get("name"), 60)
    role = clean_text(data.get("role"), 90)
    category = data.get("category")
    city = data.get("city")
    vibe = clean_text(data.get("vibe"), 600)
    starter = clean_text(data.get("starter"), 160)
    intents = [i for i in (data.get("intents") or []) if i in INTENTS]
    goals = [clean_text(g, 40).lower() for g in str(data.get("goals") or "").split(",")]
    goals = [g for g in goals if g][:5]

    errors = []
    if len(name) < 2:
        errors.append("Please enter your name.")
    if len(role) < 3:
        errors.append("Please tell us what you do.")
    if category not in CATEGORIES:
        errors.append("Please pick a category.")
    if city not in CITIES:
        errors.append("Please pick a city.")
    if not intents:
        errors.append("Pick at least one chat intent.")
    if len(vibe) < 10:
        errors.append("Your coffee vibe check needs at least a sentence (speak or type it).")
    if not data.get("consent"):
        errors.append("Please confirm the verification and safety pledge.")
    if errors:
        return jsonify({"error": " ".join(errors)}), 400

    profile = {
        "id": "me", "name": name, "role": role, "category": category, "city": city,
        "verification": f"Demo-Verified · {category} · {city}",
        "intents": intents, "goals": goals, "vibe": vibe,
        "starter": starter or "What are you working on that excites you right now?",
        "emoji": EMOJI_BY_CATEGORY[category], "color": "#8a4b21",
    }
    with LOCK:
        state = load_state()
        state["me"] = profile
        save_state(state)
        return jsonify(public_state(state))


@app.post("/api/swipe")
def swipe():
    data = request.get_json(silent=True) or {}
    profile_id = data.get("profile_id")
    direction = data.get("direction")
    note = clean_text(data.get("intro_note"), 500)
    if direction not in ("left", "right"):
        return jsonify({"error": "Direction must be left or right."}), 400
    with LOCK:
        state = load_state()
        if not state["me"]:
            return jsonify({"error": "Create your verified profile first."}), 400
        profile = find_profile(state, profile_id)
        if not profile or profile_id == "me":
            return jsonify({"error": "Profile not found."}), 404
        if any(s["profile_id"] == profile_id for s in state["swipes"]):
            return jsonify({"error": "You already swiped on this profile."}), 400

        status, match = "passed", None
        if direction == "right":
            note = note or "Hi! I'd love a 15-minute coffee chat. Open to it?"
            if profile.get("demo_opt_in"):  # demo: counterpart opts in -> mutual
                status = "matched"
                match = {"id": uuid.uuid4().hex[:8], "profile_id": profile_id,
                         "intro_note": note, "reply": profile.get("auto_reply", ""),
                         "created": now_iso(), "brief": None}
                state["matches"].append(match)
            else:
                status = "pending"
        state["swipes"].append({"profile_id": profile_id, "direction": direction,
                                "intro_note": note, "status": status, "created": now_iso()})
        save_state(state)
        result = {"result": status, "name": profile["name"]}
        result.update(public_state(state))
        return jsonify(result)


@app.post("/api/brief")
def brief():
    data = request.get_json(silent=True) or {}
    with LOCK:
        state = load_state()
        match = next((m for m in state["matches"] if m["id"] == data.get("match_id")), None)
        if not match or not state["me"]:
            return jsonify({"error": "Match not found."}), 404
        other = find_profile(state, match["profile_id"])
        match["brief"] = make_brief(state["me"], other, match["intro_note"])
        match["brief"]["generated"] = now_iso()
        save_state(state)
        return jsonify(public_state(state))


@app.post("/api/unmatch")
def unmatch():
    data = request.get_json(silent=True) or {}
    with LOCK:
        state = load_state()
        match = next((m for m in state["matches"] if m["id"] == data.get("match_id")), None)
        if not match:
            return jsonify({"error": "Match not found."}), 404
        state["matches"] = [m for m in state["matches"] if m["id"] != match["id"]]
        state["reports"].append({
            "profile_id": match["profile_id"],
            "reason": clean_text(data.get("reason"), 200) or "Not specified",
            "reported": bool(data.get("report")),
            "created": now_iso(),
        })
        save_state(state)
        return jsonify(public_state(state))


@app.post("/api/reset")
def reset():
    with LOCK:
        state = default_state()
        save_state(state)
        return jsonify(public_state(state))


if __name__ == "__main__":
    load_state()  # create data/brewed_state.json on first start
    app.run(host="0.0.0.0", port=5000, debug=False)