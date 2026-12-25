"""Soru -> SQL -> sonuç -> cevap akışı."""
import json
import time
from dataclasses import dataclass, field

from . import config, prompts
from .context import DatabaseContext, as_data, similar_examples
from .database import GuardedDatabase, QueryError, QueryResult
from .llm import LLMError, Usage
from .rules import rule_warnings
from .text import format_number, redact_emails, unsupported_numbers


NO_RESULT = "Bu soruya uyan kayıt bulunamadı."


@dataclass
class Answer:
    question: str
    answer: str
    sql: str | None = None
    rows: list | None = None
    columns: list | None = None
    action: str = "error"           # sql | clarify | refuse | error
    attempts: int = 0
    rule_warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    answer_fallback: bool = False
    seconds: float = 0.0
    usage: Usage = field(default_factory=Usage)


class Assistant:
    def __init__(self, db_path: str, llm):
        self.llm = llm
        self.context = DatabaseContext(db_path)
        self.db = GuardedDatabase(db_path)
        self.system = prompts.SQL_SYSTEM + "\n" + self.context.describe()

    def ask(self, question: str) -> Answer:
        start = time.monotonic()
        result = Answer(question=question, answer="")
        text = question.strip()
        if not text:
            result.action, result.answer = "clarify", "Soru boş görünüyor. Ne öğrenmek istersiniz?"
        elif len(text) > config.MAX_QUESTION_CHARS:
            result.action, result.answer = "clarify", "Soru çok uzun. Daha kısa ve tek bir soru sorar mısınız?"
        else:
            try:
                self._answer(text, result)
            except LLMError as exc:
                result.errors.append(str(exc))
                result.answer = "Şu anda cevap üretemedim. Lütfen birazdan tekrar deneyin."
        result.answer = redact_emails(result.answer)
        result.seconds = time.monotonic() - start
        return result

    def _answer(self, question: str, result: Answer) -> None:
        messages = [{"role": "user", "text": self._user_prompt(question)}]
        for attempt in range(1, config.MAX_SQL_ATTEMPTS + 1):
            result.attempts = attempt
            text = self.llm.complete(self.system, messages, result.usage, config.SQL_THINKING, prompts.SQL_SCHEMA)
            try:
                plan = json.loads(text)
            except json.JSONDecodeError as exc:
                raise LLMError("Model geçerli JSON döndürmedi.") from exc

            if plan["action"] == "clarify":
                result.action = "clarify"
                result.answer = plan["message"] or "Sorunuzu biraz daha açar mısınız?"
                return
            if plan["action"] == "refuse":
                self._refuse(plan, result)
                return
            if not result.rule_warnings and attempt < config.MAX_SQL_ATTEMPTS:  # en çok bir kez sorulur
                result.rule_warnings = rule_warnings(plan["sql"])
                if result.rule_warnings:
                    messages += [
                        {"role": "model", "text": text},
                        {"role": "user", "text": "Sorguyu çalıştırmadan önce şu noktaları denetle:\n- "
                         + "\n- ".join(result.rule_warnings)
                         + "\nHata varsa düzelt; sorgu zaten doğruysa aynısını yeniden gönder."},
                    ]
                    continue
            try:
                data = self.db.run(plan["sql"])
            except QueryError as exc:
                result.errors.append(str(exc))
                messages += [
                    {"role": "model", "text": text},
                    {"role": "user", "text": f"Sorgu çalışmadı: {exc}\nHatayı gider ve aynı soruya yeniden cevap ver."},
                ]
                continue
            result.action, result.sql = "sql", plan["sql"]
            result.rows, result.columns = data.rows, data.columns
            result.answer = self._summarize(question, plan, data, result)
            return
        result.answer = "Bu soru için çalışan bir sorgu oluşturamadım. Soruyu farklı ifade etmeyi deneyebilirsiniz."

    def _user_prompt(self, question: str) -> str:
        examples = "\n\n".join(
            f"Soru: {e['question']}\nVarsayımlar: {as_data(e['assumptions'])}\nSQL: {e['sql']}"
            for e in similar_examples(question))
        return (f"<benzer_ornekler>\n{examples}\n</benzer_ornekler>\n\n"
                f"<eslesen_degerler>\n{self.context.link_entities(question)}\n</eslesen_degerler>\n\n"
                f"<soru>\n{question}\n</soru>")

    @staticmethod
    def _refuse(plan: dict, result: Answer) -> None:
        result.action = "refuse"
        reason = plan["refusal_reason"]
        # Yazma ve kişisel veri redleri sabit metindir; modelin ifadesine bırakılmaz.
        result.answer = prompts.REFUSALS.get(reason, prompts.REFUSALS["out_of_scope"])
        if reason not in ("write", "pii") and plan["message"]:
            result.answer = plan["message"]

    def _summarize(self, question: str, plan: dict, data: QueryResult, result: Answer) -> str:
        shown = data.rows[: config.MAX_ROWS_IN_PROMPT]
        coverage = f"Veri kapsamı: {self.context.date_range[0]} – {self.context.date_range[1]}."
        note = f"Sonuç {len(data.rows)}{'+' if data.truncated else ''} satır; ilk {len(shown)} satır aşağıda."
        prompt = (f"<soru>\n{question}\n</soru>\n<sql>\n{plan['sql']}\n</sql>\n{coverage} {note}\n"
                  f"<sonuc>\n{as_data({'sutunlar': data.columns, 'satirlar': shown})}\n</sonuc>")
        try:
            text = self.llm.complete(prompts.ANSWER_SYSTEM, [{"role": "user", "text": prompt}],
                                     result.usage, config.ANSWER_THINKING).strip()
            invented = unsupported_numbers(text, data.rows, question, plan["sql"], coverage, note)
            if invented:
                result.errors.append(f"Özet, sonuçta olmayan sayı içeriyordu: {invented}")
                text = ""
        except LLMError as exc:
            result.errors.append(str(exc))
            text = ""
        if not text:
            result.answer_fallback, text = True, plain_answer(data)
            if text == NO_RESULT:
                text += " " + coverage
        if data.truncated:
            text += f"\nNot: Sonuç çok uzun olduğu için ilk {len(data.rows)} satırla sınırlandı."
        if plan["assumptions"]:
            text += "\nVarsayım: " + " ".join(a.strip() for a in plan["assumptions"])
        return text


def plain_answer(data: QueryResult, limit: int = 12) -> str:
    """Modelsiz yedek cevap: sonuç tablosunu olduğu gibi, Türkçe sayı biçimiyle yazar."""
    if not data.rows or all(cell is None for row in data.rows for cell in row):
        return NO_RESULT
    show = lambda cell: "boş" if cell is None else format_number(cell)
    if len(data.rows) == 1 and len(data.rows[0]) == 1:
        return f"Sonuç: {show(data.rows[0][0])}"
    lines = [" | ".join(data.columns)] + [" | ".join(map(show, row)) for row in data.rows[:limit]]
    if len(data.rows) > limit:
        lines.append(f"… ve {len(data.rows) - limit} satır daha")
    return "\n".join(lines)
