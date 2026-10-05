"""This module measures the decoded content pypdf will parse for one PDF page.

page_bytes adds the page content stream and every form XObject the page can reach
through its resources, nested forms too, each form once. The millage-dor and
income-limits-fhfc readers count it against their content cap, so a small file whose
forms hold millions of operators is refused before pypdf parses any of them.
Session 03 made it after a review found form streams outside the content cap.
"""

from typing import Any


class TooManyForms(ValueError):
    """A page reaches more form XObjects than the reader allows."""


def _resolved(value: Any) -> Any:
    return value.get_object() if hasattr(value, "get_object") else value


def page_bytes(page: Any, limit: int, max_forms: int) -> int:
    """Return the decoded bytes of page's content and reachable forms.

    The count stops once it passes limit, so the caller sees a number over its cap
    without every form being decoded. A form reached twice (or in a cycle) is counted
    once; a page reaching more than max_forms forms raises TooManyForms.
    """
    stream = page.get_contents()
    total = len(stream.get_data()) if stream is not None else 0
    seen: set[Any] = set()
    todo = [page.get("/Resources")]
    while todo and total <= limit:
        resources = _resolved(todo.pop())
        if not hasattr(resources, "get"):
            continue
        xobjects = _resolved(resources.get("/XObject"))
        for ref in xobjects.values() if hasattr(xobjects, "values") else []:
            key = (ref.idnum, ref.generation) if hasattr(ref, "idnum") else id(ref)
            form = _resolved(ref)
            if (
                key in seen
                or not hasattr(form, "get")
                or form.get("/Subtype") != "/Form"
            ):
                continue
            seen.add(key)
            if len(seen) > max_forms:
                raise TooManyForms(f"reaches more than {max_forms} form XObjects")
            total += len(form.get_data())
            if total > limit:
                break
            todo.append(form.get("/Resources"))
    return total
