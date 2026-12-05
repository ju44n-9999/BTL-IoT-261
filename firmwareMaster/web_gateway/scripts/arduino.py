"""Build the shared web gateway components and embed the UI in the Arduino image."""
import json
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

generated = output / "generated"
assets = json.dumps((generated / "web.bin").as_posix())
assembly = generated / "web.S"
assembly.write_text(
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
env.Depends("$BUILD_DIR/web_assets/web.S.o", str(generated / "web.bin"))
