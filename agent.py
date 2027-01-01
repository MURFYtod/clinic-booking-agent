"""The booking conversation. Rules decide every step; AI only reads messages."""
import re
from datetime import date, timedelta

import clinic
from store import Store
from understand import INTENTS, Reader

EMERGENCY = re.compile(r"chest pain|heart attack|stroke|can'?t breathe|cannot breathe|trouble breathing|not breathing|"
                       r"unconscious|overdose|severe bleeding|bleeding (a lot|heavily)|emergency|suicid|kill myself|end my life", re.I)
URGENT = ("If you or someone else may be in danger, please call your local emergency number now. "
          "I can only book routine visits, and nobody is watching this chat.")
MAX_TURNS = 60


class Agent:
    def __init__(self, store: Store, reader: Reader):
        self.store, self.reader = store, reader

    # ---- entry points -------------------------------------------------
    def start(self) -> dict:
        sid, state = self.store.new_session()
        return self._view(sid, state, [bot("Hello, I can book your visit. What's your full name?")])

    def message(self, sid: str, text: str = "", slot: dict | None = None) -> dict | None:
        state = self.store.load(sid)
        if state is None:
            return None
        state["turns"] += 1
        if state["turns"] > MAX_TURNS:
            return self._view(sid, state, [bot("That's the limit for one demo chat. Please start again.")], chips=["Start again"])
        if EMERGENCY.search(text):
            self.store.save(sid, state)
            return self._view(sid, state, [bot(URGENT)], chips=[])
        smart = False
        if slot:
            fields = {"day": str(slot.get("day", "")), "time": str(slot.get("time", ""))}
        else:
            fields, smart = self.reader.read(text, self._step(state), state)
        out = self._handle(sid, state, fields)
        self.store.save(sid, state)
        return self._view(sid, state, out, smart)

    # ---- conversation --------------------------------------------------
    def _handle(self, sid: str, state: dict, f: dict) -> list[dict]:
        intent = f.get("intent") if f.get("intent") in INTENTS else "book"
        out = []
        if intent == "restart":
            self.store.release(sid)
            turns = state["turns"]
            state.clear()
            state["turns"] = turns
            return [bot("Starting again. What's the patient's full name?")]
        if intent in ("cancel", "move") and state.get("booked"):
            self.store.release(sid)
            for key in ("booked", "day", "block"):
                state.pop(key, None)
            if intent == "cancel":
                state["cancelled"] = True
                return [fact("Cancelled.", "The time is free again and the reminders are off.")]
            out.append(fact("Old time released.", "Please pick a new one."))
        elif intent == "cancel":
            return [bot("There's no visit to cancel yet.")] + self._next(sid, state, "", False)
        if state.get("booked"):
            return [bot(clean(f.get("answer")) or ("You're welcome. See you then." if f.get("thanks") else "Your visit is booked. Would you like to change it?"))]
        state.pop("cancelled", None)

        asked, before = self._step(state), self._known(state)
        problem = self._merge(state, f)
        if problem:
            out.append(bot(problem))
        elif intent == "question" and clean(f.get("answer")):
            out.append(bot(clean(f["answer"])))
        if state.get("name") and state.get("phone") and "length" not in state:
            found = self.store.find_patient(state["name"], state["phone"])
            returning = bool(found and found.visits)
            state["returning"] = returning
            state["length"] = clinic.RETURNING_BLOCKS if returning else clinic.NEW_BLOCKS
            out.append(fact("Record found.", f"{found.visits} past visits, so this is a 30 minute visit.") if returning
                       else fact("No record found.", "New patient, so this is a 60 minute visit."))
        lead = ""
        if self._step(state) == asked and not out:
            if self._known(state) != before or f.get("earliest"):
                lead = "Noted. " if asked != "time" else ""
            elif not f.get("hello"):
                lead = "Sorry, I didn't get that. "
        return out + self._next(sid, state, lead, bool(problem))

    @staticmethod
    def _known(state: dict) -> tuple:
        return tuple(state.get(k) for k in ("name", "phone", "doctor", "day", "block", "part", "insurance"))

    def _merge(self, state: dict, f: dict) -> str | None:
        """Keeps only values that pass the checks. Returns a problem to mention, if any."""
        problem = None
        if "length" not in state:
            name = re.sub(r"\s+", " ", str(f.get("name") or "")).strip(" .,")[:60]
            if name:
                if re.fullmatch(r"[^\W\d_][\w'.-]*( [^\W\d_][\w'.-]*)+", name):
                    state["name"] = name.title() if name.islower() else name
                elif "name" not in state:
                    problem = "I need a first and last name."
            digits = re.sub(r"\D", "", str(f.get("phone") or ""))
            if digits:
                if 7 <= len(digits) <= 15:
                    state["phone"] = digits
                else:
                    problem = "That phone number doesn't look complete."
        doctor = str(f.get("doctor") or "").lower()
        if doctor in clinic.DOCTORS and doctor != state.get("doctor"):
            state["doctor"] = doctor
            state.pop("block", None)
        insurer = next((i for i in clinic.INSURERS if i.lower() == str(f.get("insurance") or "").lower()), None)
        if insurer:
            state["insurance"] = insurer
        if f.get("earliest"):
            for key in ("day", "part", "block"):
                state.pop(key, None)
        if f.get("day"):
            try:
                day = date.fromisoformat(str(f["day"]))
            except ValueError:
                day = None
            if day in clinic.days():
                if day.isoformat() != state.get("day"):
                    state.pop("block", None)
                state["day"] = day.isoformat()
            elif day:
                state.pop("day", None)
                state.pop("block", None)
                problem = f"I can book from {clinic.full(clinic.days()[0])} to {clinic.full(clinic.days()[-1])}, Monday to Friday."
        match = re.fullmatch(r"(\d{1,2}):(\d\d)", str(f.get("time") or ""))
        if match:
            hour, minute = int(match[1]), int(match[2])
            if hour < 24 and minute in (0, 30):
                state["block"] = hour * 2 + minute // 30
            else:
                problem = "Visits start on the hour or half hour."
        if f.get("part") in ("morning", "afternoon"):
            state["part"] = f["part"]
        return problem

    def _step(self, state: dict) -> str:
        for key in ("name", "phone", "doctor"):
            if key not in state:
                return key
        if state.get("booked") or state.get("cancelled"):
            return "done"
        return "insurance" if "block" in state and "day" in state else "time"

    def _next(self, sid: str, state: dict, lead: str, had_problem: bool) -> list[dict]:
        step = self._step(state)
        if step == "name":
            return [] if had_problem else [bot(lead + "What's the patient's full name?")]
        if step == "phone":
            return [] if had_problem else [bot(lead + ("What's the phone number?" if lead else "And the phone number? I use it to find the record."))]
        if step == "doctor":
            return [bot((lead or ("" if had_problem else f"Thanks, {state['name'].split()[0]}. ")) + "Which doctor would you like to see?")]
        doctor, length = state["doctor"], state["length"]
        name = clinic.DOCTORS[doctor][0]
        if "block" in state:
            wanted = state["block"]
            if "day" not in state:
                day = next((d for d in clinic.days() if wanted in self.store.free(doctor, d, length)), None)
                if day:
                    state["day"] = day.isoformat()
            if "day" not in state or wanted not in self.store.free(doctor, date.fromisoformat(state["day"]), length):
                state.pop("block")
                why = "The clinic is closed for lunch then." if clinic.LUNCH <= wanted < clinic.LUNCH_END else (
                    f"{clinic.clock(wanted)} isn't free for a {length * 30} minute visit.")
                return [bot(f"{why} {self._offer_line(state)}")]
            if "insurance" not in state:
                return [bot(f"{clinic.full(date.fromisoformat(state['day']))} at {clinic.clock(wanted)} is free. Which insurance do you have?" if not lead.startswith("Sorry") else lead + f"Please choose one: {', '.join(clinic.INSURERS)}.")]
            return self._book(sid, state)
        lead = lead or ("" if had_problem else f"{name}, {clinic.DOCTORS[doctor][1].lower()}. ")
        return [bot(lead + self._offer_line(state))]

    def _offer_line(self, state: dict) -> str:
        offers = self._offers(state)
        if not offers and state.pop("part", None) and self._offers(state):
            return "Nothing is free in that part of the day, but these times are."
        if not offers:
            return "There's nothing free then. Please try another day or doctor."
        return "These times are free. Pick one here or on the calendar."

    def _offers(self, state: dict) -> list[tuple[date, int]]:
        picked = []
        chosen = date.fromisoformat(state["day"]) if state.get("day") else None
        for day in [chosen] if chosen else clinic.days():
            free = self.store.free(state["doctor"], day, state["length"])
            if state.get("part"):
                free = [b for b in free if (b < clinic.LUNCH) == (state["part"] == "morning")]
            picked += [(day, b) for b in (free[:4] if chosen else free[:1])]
        return picked[:4]

    def _book(self, sid: str, state: dict) -> list[dict]:
        day, block = date.fromisoformat(state["day"]), state["block"]
        name = clinic.DOCTORS[state["doctor"]][0]
        if not self.store.book(sid, state["doctor"], day, block, state["length"]):
            state.pop("block")
            return [bot(f"Someone has just taken that time. {self._offer_line(state)}")]
        state["booked"] = True
        state.pop("part", None)
        return [fact("Booked.", f"{name}, {clinic.full(day)} at {clinic.clock(block)}, {state['length'] * 30} minutes. Three reminders are set."),
                bot("See you then." if state["returning"] else "See you then. An intake form goes out with your confirmation.")]

    # ---- what the page shows --------------------------------------------
    def _view(self, sid: str, state: dict, messages: list[dict], smart: bool = False, chips: list | None = None) -> dict:
        step = self._step(state)
        doctor = state.get("doctor", "smith")
        if chips is None:
            chips = {"name": ["Maya Kapoor", "Arjun Rao"],
                     "phone": ["555 0101" if state.get("name") == "Maya Kapoor" else "555 0199"],
                     "doctor": [f"{n}, {s.lower()}" for n, s in clinic.DOCTORS.values()],
                     "insurance": clinic.INSURERS,
                     "done": ["Book another patient"] if state.get("cancelled") else ["Move the visit", "Cancel the visit", "Book another patient"],
                     }.get(step) or [f"{clinic.short(d)}, {clinic.clock(b)}" for d, b in self._offers(state)]
        calendar = []
        for day in clinic.days():
            taken = self.store.taken(doctor, day)
            mine = sorted(b for b, s in taken.items() if s == sid)
            calendar.append({
                "day": day.isoformat(), "label": clinic.short(day),
                "busy": sorted((clinic.sample_busy(doctor, day) | set(taken)) - set(mine)),
                "mine": {"start": mine[0], "length": len(mine), "name": state.get("name", "")} if mine else None,
                "free": self.store.free(doctor, day, state["length"]) if step in ("time", "insurance") else []})
        return {"session": sid, "messages": messages, "chips": chips, "step": step, "ai": bool(self.reader.key), "read_by_ai": smart,
                "doctor": clinic.DOCTORS[doctor][0], "field": clinic.DOCTORS[doctor][1],
                "minutes": state.get("length", 0) * 30, "calendar": calendar, "outbox": self._outbox(state)}

    def _outbox(self, state: dict) -> list[list[str]]:
        """What the clinic would send. Nothing leaves this app."""
        if not state.get("booked"):
            return []
        day, block = date.fromisoformat(state["day"]), state["block"]

        def before(hours: int) -> str:
            at = block - hours * 2
            when = day
            while at < 0:
                at, when = at + 48, when - timedelta(days=1)
            return f"{clinic.short(when)}, {clinic.clock(at)}"
        new = not state["returning"]
        return [["Now, text", f"You're booked with {clinic.DOCTORS[state['doctor']][0]} on {clinic.full(day)} at {clinic.clock(block)}."],
                ["Now, email", "Confirmation, with your intake form attached." if new else "Confirmation and visit details."],
                [before(24), "Reminder of your visit."],
                [before(2), "Have you filled in your form?" if new else "Anything changed since last time?"],
                [before(1), "Please confirm you are coming."]]


def bot(text: str) -> dict:
    return {"kind": "bot", "text": text.strip()}


def fact(title: str, text: str) -> dict:
    return {"kind": "fact", "title": title, "text": text}


def clean(answer) -> str:
    """An AI answer may inform. It may not claim a booking."""
    text = re.sub(r"\s+", " ", str(answer or "")).strip()[:280]
    return "" if text.lower() in ("", "null", "none") or re.search(r"\b(booked|confirmed|scheduled) (you|your|for you)|(is|are|been) (now )?(booked|confirmed|scheduled)", text, re.I) else text
