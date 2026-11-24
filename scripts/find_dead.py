"""找出后端里真正没人引用的文件。

上一版（find_dead.py 初稿）用正则搜 import，误报很严重：
    - `from api.routes import (trip, chat, ...)` 这种括号内多行 import 匹配不到，
      结果所有路由文件都被误判成"没人 import"
    - FastAPI 的路由函数由框架调用，看着"没人调"，但撤销不掉
    - cli/ 和 scripts/ 是入口，本来就该没人 import

这一版改成：
    1. 用 ast 解析每个文件的 import 语句，拿到真实的被引用模块集合
    2. 显式排除"入口类"文件（api/main.py 注册的路由、cli/、scripts/、__main__）
    3. 只报"整个文件没有任何别的文件 import 它"的情况

结论只给文件级，不给函数级——函数级误报率太高（装饰器注册、框架回调都看不出来）。

跑法：
    venv\\Scripts\\python.exe -X utf8 -m scripts.find_dead
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_PARTS = {"venv", "__pycache__", ".git", "web", "node_modules", "checkpoints"}


def py_files():
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()

        if any(part in SKIP_PARTS for part in rel.split("/")):
            continue

        yield path, rel


def module_name(rel: str) -> str:
    """a/b/c.py -> a.b.c；a/b/__init__.py -> a.b"""
    name = rel[:-3].replace("/", ".")

    if name.endswith(".__init__"):
        name = name[: -len(".__init__")]

    return name


def imported_modules(src: str) -> set[str]:
    """ast 解析出这个文件 import 了哪些模块（包括 from X import Y 里的 X）。"""
    names: set[str] = set()

    try:
        tree = ast.parse(src)
    except SyntaxError:
        return names

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)

        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.add(node.module)
                # from a.b import c 里的 c 也可能是个模块
                for alias in node.names:
                    names.add(f"{node.module}.{alias.name}")

    return names


# 这些文件是"入口"，不靠别人 import 它活
def is_entry(rel: str) -> bool:
    if rel.startswith("cli/") or rel.startswith("scripts/"):
        return True

    if rel == "api/main.py" or rel == "common/main.py":
        return True

    if rel.endswith("__init__.py"):
        return True

    return False


def main():
    files = list(py_files())
    sources = {rel: path.read_text(encoding="utf-8", errors="ignore") for path, rel in files}

    # 每个文件 import 了什么
    imports = {rel: imported_modules(src) for rel, src in sources.items()}

    # 被 import 过的模块名集合（去掉定义它的那个文件自己）
    referenced: set[str] = set()

    for rel, names in imports.items():
        for name in names:
            referenced.add(name)
            # 也把父模块记上：from a.b import c 会让 a.b 被用到
            parts = name.split(".")
            for i in range(1, len(parts)):
                referenced.add(".".join(parts[:i]))

    print("=" * 72)
    print("没有任何别的文件 import 它的模块")
    print("=" * 72)

    orphans = []

    for rel in sorted(sources):
        if is_entry(rel):
            continue

        mod = module_name(rel)

        if mod in referenced:
            continue

        lines = len(sources[rel].splitlines())
        orphans.append((rel, lines, mod))
        print(f"  {lines:5d} 行  {rel}")

    print()
    print(f"小计: {len(orphans)} 个文件, {sum(l for _, l, _ in orphans)} 行")

    # 额外：模块内部的顶层函数，哪个全项目只出现一次（定义处）
    print()
    print("=" * 72)
    print("顶层函数：全项目只在定义处出现一次（姑且当作没人调用）")
    print("=" * 72)

    everything = "\n".join(sources.values())
    bare_funcs = []

    for rel, src in sources.items():
        if is_entry(rel) or rel.endswith("__init__.py"):
            continue

        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue

        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            name = node.name

            # 私有函数同文件内会用，跳过
            if name.startswith("_"):
                continue

            # 路由处理函数和工具函数由框架/装饰器挂走，跳过
            decorators = " ".join(ast.unparse(d) for d in node.decorator_list)
            if "router." in decorators or "tool" in decorators:
                continue

            # 全项目里这个名字出现的次数（.py 源码里按单词搜）
            count = sum(
                1
                for other_rel, other_src in sources.items()
                for _ in _iter_name(other_src, name)
            )

            if count <= 1:
                span = node.end_lineno - node.lineno + 1
                bare_funcs.append((rel, name, span))
                print(f"  {span:5d} 行  {rel}::{name}()")

    print()
    print(f"小计: {len(bare_funcs)} 个函数, {sum(s for _, _, s in bare_funcs)} 行")


def _iter_name(src: str, name: str):
    """在源码里找这个名字作为独立标识符出现的位置。"""
    import io
    import tokenize

    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.NAME and tok.string == name:
                yield tok
    except (tokenize.TokenError, IndentationError):
        return


if __name__ == "__main__":
    main()
