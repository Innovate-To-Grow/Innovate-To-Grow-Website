"""Builders for schema items used by the schema/answer tests (pure data, no database)."""

from apps.dynamic_forms.services.schema import AnswerError, SchemaError, normalize_answer, validate_items


def question(type_="short_text", item_id="q_test", label="Question", **fields) -> dict:
    return {"id": item_id, "type": type_, "label": label, **fields}


def layout(type_="section", item_id="l_test", **fields) -> dict:
    return {"id": item_id, "type": type_, **fields}


def options(*labels) -> list[dict]:
    return [{"id": f"opt_{index}", "label": label} for index, label in enumerate(labels)]


def normalized(type_="short_text", *, access_mode="public", **fields) -> dict:
    """One validated question item."""
    return validate_items([question(type_, **fields)], access_mode=access_mode)[0]


class SchemaAssertions:
    """Mixin for SimpleTestCase subclasses."""

    def schema_errors(self, items, *, access_mode="public", previous_items=None) -> dict:
        with self.assertRaises(SchemaError) as ctx:
            validate_items(items, access_mode=access_mode, previous_items=previous_items)
        return ctx.exception.errors

    def item_errors(self, item, *, access_mode="public") -> list[str]:
        errors = self.schema_errors([item], access_mode=access_mode)
        return errors[item["id"]]

    def assertItemError(self, item, fragment, *, access_mode="public"):
        messages = self.item_errors(item, access_mode=access_mode)
        self.assertTrue(any(fragment in message for message in messages), f"{fragment!r} not in {messages!r}")

    def assertValid(self, item, *, access_mode="public") -> dict:
        return validate_items([item], access_mode=access_mode)[0]


class AnswerAssertions:
    """Mixin for SimpleTestCase subclasses checking normalize_answer()."""

    def value(self, item, raw):
        answer = normalize_answer(item, raw)
        return None if answer is None else answer.value

    def messages(self, item, raw) -> list[str]:
        with self.assertRaises(AnswerError) as ctx:
            normalize_answer(item, raw)
        return ctx.exception.messages
