"""Build the shared web gateway components and embed the UI in the Arduino image."""
import json
import hashlib
from pathlib import Path
import subprocess

Import("env")

gateway = Path(env.subst("$PROJECT_DIR")) / "web_gateway"
output = Path(env.subst("$BUILD_DIR")) / "web_gateway_artifacts"
subprocess.run(
    [env.subst("$PYTHONEXE"), str(gateway / "scripts/build_ui.py"), "--output-dir", str(output)],
    check=True,
)
env.Prepend(CPPPATH=[str(output / "inc")])
# Use the same private radio key for the shared master/slave transport.
env.Append(CPPPATH=[str(gateway.parents[1] / "firmwareSlave" / "include")])

generated = output / "generated"
assets = json.dumps((generated / "web.bin").as_posix())
assembly = generated / "web.S"
ui_digest = hashlib.sha256((generated / "web.bin").read_bytes()).hexdigest()
assembly.write_text(
    f"# UI SHA256: {ui_digest}\n"
    '.section .rodata.web_gateway,"a",@progbits\n'
    ".balign 4\n"
    ".global _binary_web_bin_start\n"
    "_binary_web_bin_start:\n"
    f".incbin {assets}\n",
    encoding="ascii",
)

env.BuildSources(
    "$BUILD_DIR/web_gateway",
    str(gateway / "src"),
    "+<network.c> +<control_bridge.c> +<radio_protocol.c> +<server.c>",
)
env.BuildSources("$BUILD_DIR/web_assets", str(generated), "+<web.S>")
# BuildSources returns None; attach dependency to the actual .S object node.
env.Depends(env.File("$BUILD_DIR/web_assets/web.o"), env.File(str(generated / "web.bin")))
