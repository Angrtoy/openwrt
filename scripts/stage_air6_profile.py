"""Stage the provisioned Air6 profile in a new directory, without touching any device."""
from pathlib import Path
import argparse
import shutil

ROOT = Path(__file__).resolve().parents[1]


def stage(output):
    output = output.resolve()
    for source in (ROOT / "custom_files", ROOT / "profiles/air6"):
        if output.is_relative_to(source):
            raise ValueError("Select a directory outside the source tree")
    if output.exists():
        raise FileExistsError(output)
    shutil.copytree(ROOT / "custom_files", output, symlinks=True)
    shutil.copytree(ROOT / "profiles/air6", output, symlinks=True, dirs_exist_ok=True)
    (output / "etc/air6-single-b-experiment").unlink(missing_ok=True)
    links = output / "etc/rc.d"
    links.mkdir(exist_ok=True)
    for service, order in (("air6-b-data", 96), ("air6-sim-watch", 96), ("air6-mlo-cac", 98)):
        (links / f"S{order}{service}").symlink_to(f"../init.d/{service}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    stage(parser.parse_args().output)
