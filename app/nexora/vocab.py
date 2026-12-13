"""Italian vocabulary notebook: save words and quiz yourself.

Words are stored as JSON in nexora_files/italian_vocab.json.
The quiz flow is two steps so the model never needs to see answers early:
  1. quiz(n)  -> shows Italian words only (keeps them as the current quiz)
  2. answers() -> shows the translations of the current quiz
"""
import json
import random
from pathlib import Path


class VocabBook:
    def __init__(self, path):
        self.path = Path(path)
        self.words = []  # [{"word": str, "translation": str, "note": str}]
        self.last_quiz = []
        self._load()

    def _load(self):
        if self.path.is_file():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.words = [w for w in data if isinstance(w, dict) and w.get("word")]
            except Exception:
                self.words = []

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.words, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def add(self, word, translation, note=""):
        word = str(word).strip()
        translation = str(translation).strip()
        note = str(note or "").strip()
        if not word or not translation:
            return "لازم الكلمة والترجمة يكونوا موجودين"
        for entry in self.words:
            if entry["word"].lower() == word.lower():
                old = entry["translation"]
                entry["translation"] = translation
                entry["note"] = note
                self._save()
                return f"الكلمة «{word}» كانت محفوظة ({old}) — حدّثتها لـ «{translation}» ✅"
        self.words.append({"word": word, "translation": translation, "note": note})
        self._save()
        return f"اتحفظت ✅ {word} = {translation} (عندك دلوقتي {len(self.words)} كلمة)"

    def list_words(self):
        if not self.words:
            return "الدفتر فاضي لسه. قول مثلًا: «ضيف كلمة grazie يعني شكرًا»"
        lines = [f"📓 عندك {len(self.words)} كلمة إيطالي:"]
        for i, w in enumerate(self.words, 1):
            line = f"{i}. {w['word']} = {w['translation']}"
            if w.get("note"):
                line += f"  ({w['note']})"
            lines.append(line)
        return "\n".join(lines)

    def quiz(self, count=5):
        if not self.words:
            return "مفيش كلمات محفوظة لسه، ضيف شوية الأول."
        count = max(1, min(int(count or 5), len(self.words)))
        self.last_quiz = random.sample(self.words, count)
        lines = [f"📝 اختبار سريع ({count} كلمة) — ترجم دول بالعربي:"]
        lines.extend(f"{i}. {w['word']}" for i, w in enumerate(self.last_quiz, 1))
        lines.append("")
        lines.append("حاول لوحدك الأول، وبعدين قول «الإجابات» عشان تتصحح.")
        return "\n".join(lines)

    def answers(self):
        if not self.last_quiz:
            return "مفيش اختبار شغال دلوقتي. قول «اعملي اختبار إيطالي» الأول."
        lines = ["✅ الإجابات:"]
        for i, w in enumerate(self.last_quiz, 1):
            line = f"{i}. {w['word']} = {w['translation']}"
            if w.get("note"):
                line += f"  ({w['note']})"
            lines.append(line)
        # كل كلمة بتتحسب مرة مراجعة، فالمراجعة الجاية تبدأ باللي لسه مااتشافش.
        for word in self.last_quiz:
            for entry in self.words:
                if entry["word"] == word["word"]:
                    entry["reviews"] = int(entry.get("reviews") or 0) + 1
                    break
        self._save()
        self.last_quiz = []
        return "\n".join(lines)

    def review(self, count=5):
        """مراجعة: الأقل مراجعة الأول، عشان مفيش كلمة تفضل منسية."""
        if not self.words:
            return (
                "لسه مفيش كلمات محفوظة. قول «احفظ كلمة ciao يعني أهلاً» "
                "أو «احفظ كلمة grazie» وأنا أدوّر على معناها."
            )
        count = max(1, min(int(count or 5), len(self.words)))
        order = {id(w): i for i, w in enumerate(self.words)}
        ordered = sorted(
            self.words, key=lambda w: (int(w.get("reviews") or 0), order[id(w)])
        )
        self.last_quiz = ordered[:count]
        lines = [
            f"🔁 مراجعة: {len(self.last_quiz)} كلمة من {len(self.words)} — "
            "قول معنى كل واحدة بالعربي:"
        ]
        for i, w in enumerate(self.last_quiz, 1):
            lines.append(f"{i}. {w['word']}")
        lines.append("")
        lines.append("لما تخلص قول «الإجابات» وأنا أصححلك.")
        return "\n".join(lines)
