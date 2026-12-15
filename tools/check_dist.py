"""Build-artifact acceptance checks; run after python -m build and twine check."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv


def run(*args, cwd=None):
    subprocess.run([str(x) for x in args], cwd=cwd, check=True)


def main():
    root = Path(__file__).resolve().parents[1]
    dist = root / "dist"
    wheels, sources = list(dist.glob("*.whl")), list(dist.glob("*.tar.gz"))
    assert len(wheels) == len(sources) == 1, "build into a clean dist directory"
    with tempfile.TemporaryDirectory(prefix="rowitness dist ") as temp:
        temp = Path(temp)
        with tarfile.open(sources[0]) as archive:
            members = archive.getmembers()
            # Only extract regular files/directories beneath a single package root.
            for member in members:
                path = Path(member.name)
                assert not path.is_absolute() and ".." not in path.parts
                assert member.isfile() or member.isdir()
            archive.extractall(temp / "source")
        source = next((temp / "source").iterdir())
        for path in ("examples/predicate.py", "examples/sqlite_predicate.py",
                     "examples/input.csv", "tests/test_core.py", "tests/test_release.py",
                     "CHANGELOG.md", "SECURITY.md", "CONTRIBUTING.md"):
            assert (source / path).is_file(), f"sdist missing {path}"
        work = temp / "outside checkout"
        work.mkdir()
        for name in ("examples", "tests"):
            shutil.copytree(source / name, work / name)
        for index, artifact in enumerate((wheels[0], sources[0])):
            env = temp / f"env{index}"
            venv.EnvBuilder(with_pip=True).create(env)
            python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            cli = env / ("Scripts/rowitness.exe" if sys.platform == "win32" else "bin/rowitness")
            run(python, "-m", "pip", "install", "--no-deps", artifact, cwd=work)
            # Prove imports resolve to the installed environment, not this checkout.
            run(python, "-c", "import pathlib,rowitness,sys; assert pathlib.Path(rowitness.__file__).is_relative_to(sys.prefix)", cwd=work)
            run(python, "-m", "unittest", "discover", "-s", "tests", "-v", cwd=work)
            run(cli, "--version", cwd=work)
            for script, marker in (("predicate.py", "CONFLICTING_DUPLICATE_ID"),
                                   ("sqlite_predicate.py", "ROWITNESS_SQLITE_PRIMARY_KEY")):
                output, manifest = work / f"{index}-{script}.csv", work / f"{index}-{script}.json"
                args = ["--manifest", manifest, "--expect-exit", "42", "--stderr-contains", marker,
                        "--", python, f"examples/{script}", "{input}"]
                run(cli, "reduce", "examples/input.csv", "--output", output, *args, cwd=work)
                run(cli, "verify", output, *args, cwd=work)
    artifacts = sorted(wheels + sources)
    (dist / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in artifacts))
    print("Installed wheel and sdist passed outside-checkout tests and both demos.")


if __name__ == "__main__":
    main()
