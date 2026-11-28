"""Build the registered review tour and record the product Cargo used."""

import json
import os
from pathlib import Path
import subprocess


def main():
    metadata = Path(os.environ["RESULTS"]) / "autostart-product.json"
    metadata.unlink(missing_ok=True)
    cargo = ["cargo", "build", "--locked", "--package", "yard", "--features", "dev",
             "--message-format=json-render-diagnostics"]
    product = {}
    with subprocess.Popen(cargo, stdout=subprocess.PIPE, encoding="utf-8") as build:
        for line in build.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                print(line, end="", flush=True)
                continue
            if message["reason"] == "build-script-executed":
                env = dict(message["env"])
                if "PRODUCT_IDENTIFIER" in env:
                    product = {"identifier": env["PRODUCT_IDENTIFIER"], "name": env["PRODUCT_NAME"]}
        status = build.wait()
    if status:
        return status
    if not product:
        raise SystemExit("Cargo did not report YARD's effective product identifier.")
    metadata.write_text(json.dumps(product) + "\n", encoding="utf-8")
    print(f"Built the registered autostart tour for {product['identifier']}.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
