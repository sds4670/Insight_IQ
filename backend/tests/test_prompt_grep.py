import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = Path(__file__).resolve().parents[1] / "app"
FIX = json.loads((Path(__file__).parent / "fixtures/ask_questions.json").read_text())
EVAL_Q = ROOT / "eval" / "questions"


def _corpus() -> str:
    return "\n".join(f.read_text(encoding="utf-8") for f in APP_DIR.glob("*.py")).lower()


def test_no_question_text_appears_in_any_prompt_file():
    corpus = _corpus()
    for item in FIX["questions"]:
        assert item["question"].lower() not in corpus, (
            f"question text leaked into a prompt/source file: {item['question']!r}"
        )


def test_no_eval_question_text_appears_in_any_prompt_file():
    corpus = _corpus()
    for qfile in sorted(EVAL_Q.glob("*.json")):
        for item in json.loads(qfile.read_text(encoding="utf-8"))["questions"]:
            assert item["question"].lower() not in corpus, (
                f"eval question leaked into a prompt/source file ({qfile.name}): {item['question']!r}"
            )
