from pathlib import Path
import re


REPO_ROOT = Path(__file__).resolve().parents[1]


def test_coregraphics_framework_cache_is_defined_in_its_runtime_object(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = REPO_ROOT / "pcc_gui" / "pcc_gui_cg.py"
    output = tmp_path / "pcc_gui_cg.ll"
    compile_python(
        str(source),
        str(output),
        emit_llvm_only=True,
        python_library=True,
    )

    llvm_ir = output.read_text(encoding="utf-8")
    assert "@pcc_gui_cg_framework = global ptr null" in llvm_ir
    # The cache is read and written through the global itself or a zero-offset
    # address of it, as the unsafe global_load_ptr/global_addr lowering emits.
    addresses = {"@pcc_gui_cg_framework"} | {
        match.group(1)
        for match in re.finditer(
            r"^\s*(%\S+) = getelementptr (?:ptr|i8), ptr @pcc_gui_cg_framework, i64 0$",
            llvm_ir,
            re.M,
        )
    }
    lines = llvm_ir.splitlines()
    assert any(
        re.search(r"= load ptr, ptr (\S+)$", line)
        and re.search(r"= load ptr, ptr (\S+)$", line).group(1) in addresses
        for line in lines
    )
    assert any(
        re.search(r"store ptr %\S+, ptr (\S+?)(?:, align \d+)?$", line)
        and re.search(r"store ptr %\S+, ptr (\S+?)(?:, align \d+)?$", line).group(1) in addresses
        for line in lines
    )
