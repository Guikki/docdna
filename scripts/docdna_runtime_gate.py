"""Compare the running DocDNA HTTP process with this checkout."""
from argparse import ArgumentParser
import json
from urllib.error import URLError
from urllib.request import urlopen

from app.config.runtime_identity import analysis_runtime_identity


def verify(base_url):
    expected = analysis_runtime_identity()
    try:
        with urlopen(f"{base_url.rstrip('/')}/runtime-version", timeout=5) as response:
            observed = json.load(response)
    except (URLError, OSError, ValueError) as error:
        return {"expected": expected, "verified": False, "error": str(error)}
    matches = isinstance(observed, dict) and all(
        observed.get(key) == value for key, value in expected.items()
    )
    return {
        "expected": expected,
        "observed": observed,
        "verified": matches and observed.get("disk_source_matches") is True,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    result = verify(parser.parse_args().url)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["verified"] else 1)
