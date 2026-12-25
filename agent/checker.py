"""LLM이 만든 테스트 코드를 실행하기 전에 검사한다.

확인하는 것
- TC마다 테스트 함수가 있고, 그 함수가 대상 엔드포인트를 실제로 호출하는가
- 기대 상태 코드와 응답 필드를 확인하는 assert가 있는가
- 허용한 것(client, 일부 표준 모듈)만 쓰는가

여기서 거르지 못한 접속 시도는 실행 단계의 sandbox_conftest.py가 한 번 더 막는다.
"""

import ast
from collections.abc import Sequence
from dataclasses import dataclass, field

from .cases import Case
from .spec import METHODS, Endpoint

ALLOWED_IMPORTS = {
    "json": {"dumps", "loads"},
    "pytest": {"approx"},
    "re": {"fullmatch", "match", "search"},
    "uuid": {"uuid4"},
}
FIXTURES = {"client", "new_user"}
FORBIDDEN_NAMES = {
    "breakpoint", "compile", "delattr", "eval", "exec", "exit", "getattr", "globals",
    "input", "locals", "open", "quit", "setattr", "vars",
}  # fmt: skip
FORBIDDEN_NODES = {
    ast.While: "while 반복",
    ast.Try: "try/except (실패를 숨길 수 있음)",
    ast.TryStar: "try/except (실패를 숨길 수 있음)",
    ast.ClassDef: "class 정의",
    ast.AsyncFunctionDef: "async 함수",
    ast.Global: "global",
}


@dataclass
class CheckResult:
    file_problems: list[str] = field(default_factory=list)  # 파일 전체를 쓸 수 없음
    case_problems: dict[str, list[str]] = field(default_factory=dict)  # TC id -> 이유

    @property
    def ok(self) -> bool:
        return not self.file_problems and not self.case_problems

    def messages(self) -> list[str]:
        return self.file_problems + [
            f"test_{case_id}: {text}"
            for case_id, texts in self.case_problems.items()
            for text in texts
        ]


def clean_code(code: str) -> str:
    """이미 제공하는 것을 다시 만든 부분만 지운다. 테스트가 확인하는 내용은 바꾸지 않는다.

    - client, new_user를 다시 정의한 함수
    - 인자의 타입 표시와, 그것을 지우면 아무 데도 쓰지 않는 import
    고칠 것이 없으면 원래 글자를 그대로 돌려준다.
    """
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return code
    changed = False
    body = [
        n for n in tree.body if not (isinstance(n, ast.FunctionDef) and n.name in FIXTURES)
    ]
    if len(body) != len(tree.body):
        tree.body, changed = body, True
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.annotation:
            node.annotation, changed = None, True
        elif isinstance(node, ast.FunctionDef) and node.returns:
            node.returns, changed = None, True

    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    kept: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [
                a for a in node.names if (a.asname or a.name).split(".")[0] in used
            ]
            if len(names) != len(node.names):
                node.names, changed = names, True
            if not names:
                continue
        kept.append(node)
    tree.body = kept
    return ast.unparse(tree) + "\n" if changed else code


def check_code(
    code: str,
    cases: list[Case],
    endpoint: Endpoint,
    endpoints: Sequence[Endpoint] = (),
) -> CheckResult:
    """endpoints는 명세의 모든 API다. 주면 명세에 없는 API를 부르는 코드도 거른다."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as e:
        return CheckResult(file_problems=[f"문법 오류: {e}"])

    result = CheckResult(file_problems=_forbidden(tree))
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    names = [f.name for f in functions]
    if duplicated := sorted({n for n in names if names.count(n) > 1}):
        result.file_problems.append(f"이름이 겹치는 함수: {', '.join(duplicated)}")
    expected = {c.function for c in cases}
    if extra := sorted(n for n in names if n.startswith("test") and n not in expected):
        result.file_problems.append(f"TC에 없는 테스트 함수: {', '.join(extra)}")

    for f in functions:
        if not f.name.startswith("test"):
            result.file_problems += _mistakes(f, endpoints)

    by_name = {f.name: f for f in functions}
    for case in cases:
        function = by_name.get(case.function)
        problems = (
            _check_function(function, case, endpoint)
            if function
            else ["테스트 함수가 없음"]
        )
        if function:
            problems += _mistakes(function, endpoints)
        if problems:
            result.case_problems[case.id] = problems
    return result


def keep_functions(code: str, cases: list[Case]) -> str:
    """검사를 통과한 TC의 테스트 함수만 남긴다. 통과한 함수의 글자는 바꾸지 않는다."""
    keep = {c.function for c in cases}
    lines = code.splitlines()
    for node in ast.parse(code).body:
        if (
            isinstance(node, ast.FunctionDef)
            and node.name.startswith("test")
            and node.name not in keep
        ):
            for i in range(node.lineno - 1, node.end_lineno or node.lineno):
                lines[i] = ""
    return "\n".join(lines).strip() + "\n"


def _forbidden(tree: ast.Module) -> list[str]:
    problems: list[str] = []
    modules: dict[str, str] = {}  # 코드에서 쓰는 이름 -> 모듈
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ALLOWED_IMPORTS:
                    modules[alias.asname or alias.name] = alias.name
                else:
                    problems.append(f"허용하지 않은 import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            allowed = ALLOWED_IMPORTS.get(node.module or "", set())
            for alias in node.names:
                if node.level or alias.name not in allowed:
                    problems.append(f"허용하지 않은 import: {node.module}.{alias.name}")

    module_attributes = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                problems.append(f"허용하지 않은 속성: {node.attr}")
            if isinstance(node.value, ast.Name) and node.value.id in modules:
                module_attributes.add(node.value)
                module = modules[node.value.id]
                if node.attr not in ALLOWED_IMPORTS[module]:
                    problems.append(f"허용하지 않은 기능: {module}.{node.attr}")
            if (
                isinstance(node.value, ast.Name)
                and node.value.id == "client"
                and node.attr not in METHODS
            ):
                problems.append(f"허용하지 않은 기능: client.{node.attr}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES or node.id.startswith("__"):
                problems.append(f"허용하지 않은 이름: {node.id}")
            elif node.id in modules and node not in module_attributes:
                problems.append(f"모듈을 값으로 쓸 수 없음: {node.id}")
        for kind, text in FORBIDDEN_NODES.items():
            if isinstance(node, kind):
                problems.append(f"허용하지 않은 문법: {text}")

    for node in tree.body:
        docstring = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        if not docstring and not isinstance(
            node, ast.Import | ast.ImportFrom | ast.FunctionDef | ast.Assign
        ):
            problems.append(f"함수 밖에 둘 수 없는 코드: {node.lineno}번째 줄")
    return list(dict.fromkeys(problems))


def _check_function(
    function: ast.FunctionDef, case: Case, endpoint: Endpoint
) -> list[str]:
    problems = []
    arguments = function.args
    names = {a.arg for a in arguments.args}
    if (
        names - FIXTURES
        or arguments.vararg
        or arguments.kwarg
        or arguments.kwonlyargs
        or arguments.posonlyargs
        or arguments.defaults
    ):
        problems.append(f"인자는 {', '.join(sorted(FIXTURES))}만 쓸 수 있음")
    used = {n.id for n in ast.walk(function) if isinstance(n, ast.Name)}
    if missing := sorted((used & FIXTURES) - names):
        problems.append(f"{', '.join(missing)}을(를) 함수 인자로 받지 않음")
    if function.decorator_list:
        problems.append("데코레이터는 쓸 수 없음")
    if any(isinstance(n, ast.Return) for n in ast.walk(function)):
        problems.append("테스트 함수에서 return은 쓸 수 없음 (assert를 건너뛸 수 있음)")
    if not any(_calls_endpoint(n, endpoint) for n in ast.walk(function)):
        problems.append(f"{endpoint.label}을(를) client.{endpoint.method}(...)로 호출하지 않음")

    # 함수 바로 아래 줄에 있는 assert만 센다. if나 for 안에서는 실행되지 않을 수 있다.
    checks = [
        part
        for node in function.body
        if isinstance(node, ast.Assert)
        for part in _all_of(node.test)
    ]
    if not any(_checks_status(c, case.expected_status) for c in checks):
        problems.append(f"상태 코드가 {case.expected_status}인지 확인하는 assert가 없음")
    if case.expected_status != 204:  # 204는 본문이 없다
        derived = _names_from_body(function)
        if not any(_checks_body(c, derived) for c in checks):
            problems.append("응답 필드를 확인하는 assert가 없음")
        if case.expected_status >= 400 and any(
            _compares_error_text(c, derived) for c in checks
        ):
            problems.append(
                "명세에 없는 오류 문구를 비교함. 'detail'이 있는지만 확인해야 함"
            )
    return problems


def _all_of(test: ast.expr) -> list[ast.expr]:
    """a and b를 [a, b]로 나눈다. or로 묶인 조건은 나누지 않아 확인으로 치지 않는다."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return [part for value in test.values for part in _all_of(value)]
    return [test]


def _calls_endpoint(node: ast.AST, endpoint: Endpoint) -> bool:
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "client"
        and node.func.attr == endpoint.method
        and node.args
    ):
        return False
    url = _url_text(node.args[0])
    return url is None or _matches(url, endpoint.path)


def _mistakes(function: ast.FunctionDef, endpoints: Sequence[Endpoint]) -> list[str]:
    """실행하면 반드시 틀리는 코드: 명세에 없는 API 호출, 파이썬에 없는 문자열 기능,
    new_user()가 돌려주지 않는 값 사용."""
    problems = _new_user_mistakes(function)
    for node in ast.walk(function):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        owner, name = node.func.value, node.func.attr
        if (
            isinstance(owner, ast.Constant)
            and isinstance(owner.value, str)
            and not hasattr(str, name)
        ):
            problems.append(f"파이썬 문자열에 없는 기능: .{name} (반복은 'a' * 10)")
        if not (isinstance(owner, ast.Name) and owner.id == "client" and node.args):
            continue
        url = _url_text(node.args[0])
        if (
            endpoints
            and url is not None
            and name in METHODS
            and not any(e.method == name and _matches(url, e.path) for e in endpoints)
        ):
            problems.append(
                f"명세에 없는 API 호출: {name.upper()} {url} ([전체 API]에 있는 것만 씀)"
            )
    return list(dict.fromkeys(problems))


def _new_user_mistakes(function: ast.FunctionDef) -> list[str]:
    """new_user()는 인증 헤더만 돌려준다. 거기서 이메일이나 비밀번호를 꺼내면 KeyError가 난다."""

    def is_call(node: ast.AST) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "new_user"
        )

    nodes = list(ast.walk(function))
    from_new_user = [
        target.id
        for n in nodes
        if isinstance(n, ast.Assign) and is_call(n.value)
        for target in n.targets
        if isinstance(target, ast.Name)
    ]
    stored = [n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
    # 다른 값도 담는 변수는 어느 쪽인지 알 수 없으므로 건드리지 않는다.
    headers = {name for name in from_new_user if stored.count(name) == from_new_user.count(name)}

    problems = []
    for n in nodes:
        if is_call(n) and (n.args or n.keywords):
            problems.append("new_user()는 인자를 받지 않음")
        if (
            isinstance(n, ast.Subscript)
            and isinstance(n.ctx, ast.Load)
            and (is_call(n.value) or (isinstance(n.value, ast.Name) and n.value.id in headers))
            and isinstance(n.slice, ast.Constant)
            and n.slice.value != "Authorization"
        ):
            problems.append(
                f"new_user()가 돌려준 인증 헤더에 {n.slice.value!r}이(가) 없음. "
                "필요하면 직접 정한 값으로 가입 API를 먼저 부르고 그 값을 씀"
            )
    return problems


def _url_text(url: ast.expr) -> str | None:
    """주소의 경로 부분. 값이 들어가는 자리는 {}로 적고, 변수로 넘겨 알 수 없으면 None."""
    if isinstance(url, ast.Constant) and isinstance(url.value, str):
        return url.value.split("?")[0]
    if isinstance(url, ast.JoinedStr):
        parts = [str(v.value) if isinstance(v, ast.Constant) else "{}" for v in url.values]
        return "".join(parts).split("?")[0]
    return None


def _matches(actual: str, template: str) -> bool:
    a, t = actual.split("/"), template.split("/")
    return len(a) == len(t) and all(
        x == y or (y.startswith("{") and x != "") for x, y in zip(a, t, strict=True)
    )


def _checks_status(test: ast.expr, expected: int) -> bool:
    if not (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
    ):
        return False
    sides = [test.left, test.comparators[0]]
    return any(isinstance(s, ast.Attribute) and s.attr == "status_code" for s in sides) and any(
        isinstance(s, ast.Constant) and s.value == expected for s in sides
    )


def _uses_body(node: ast.AST, derived: set[str]) -> bool:
    return any(
        (isinstance(n, ast.Attribute) and n.attr == "json")
        or (isinstance(n, ast.Name) and n.id in derived)
        for n in ast.walk(node)
    )


def _names_from_body(function: ast.FunctionDef) -> set[str]:
    """r.json()에서 나온 값을 담은 변수 이름들."""
    derived: set[str] = set()
    while True:
        found = {
            name.id
            for node in ast.walk(function)
            if isinstance(node, ast.Assign) and _uses_body(node.value, derived)
            for target in node.targets
            for name in ast.walk(target)
            if isinstance(name, ast.Name)
        }
        if found <= derived:
            return derived
        derived |= found


def _checks_body(test: ast.expr, derived: set[str]) -> bool:
    """본문 값을 비교하거나 특정 필드를 꺼내 본다. assert r.json()만으로는 부족하다."""
    if not _uses_body(test, derived):
        return False
    return any(isinstance(n, ast.Compare | ast.Subscript) for n in ast.walk(test))


def _compares_error_text(test: ast.expr, derived: set[str]) -> bool:
    """오류 응답의 값을 글자와 비교하는가. 오류 위치(loc)와 필드가 있는지 보는 것은 괜찮다."""
    if not isinstance(test, ast.Compare) or not _uses_body(test, derived):
        return False
    sides = [test.left, *test.comparators]
    texts = {
        n.value for n in ast.walk(test) if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    if "loc" in texts:
        return False
    if isinstance(test.ops[0], ast.Eq):
        return any(
            not _uses_body(side, derived)
            and any(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in ast.walk(side))
            for side in sides
        )
    # "문구" in r.json()["detail"]은 문구 비교, "detail" in r.json()은 필드 확인이다.
    return (
        isinstance(test.ops[0], ast.In)
        and isinstance(test.left, ast.Constant)
        and isinstance(test.left.value, str)
        and any(isinstance(n, ast.Subscript) for n in ast.walk(test.comparators[0]))
    )
