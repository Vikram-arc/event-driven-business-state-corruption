"""Apply a revision-locked integration patch to a separate, clean linked worktree."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

KIT = Path(__file__).resolve().parents[1]
BRANCH = "research/witness-validation"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def apply(root, expected_revision, *, check_only=False):
    root = root.resolve()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    manifest = json.loads((KIT / "patch-manifest.json").read_text())
    require(expected_revision == manifest["application_revision"], "Expected revision mismatch")
    require(Path(git("rev-parse", "--show-toplevel")).resolve() == root, "Specify exact worktree root")
    require(git("rev-parse", "HEAD") == expected_revision, "Not the frozen baseline revision")
    require(git("branch", "--show-current") == BRANCH, f"Use dedicated branch {BRANCH}")
    # In a linked worktree .git is a file; the primary checkout is never patched.
    require((root / ".git").is_file(), "Refusing to modify primary checkout")
    require(not git("status", "--porcelain", "--untracked-files=all"), "Worktree must be clean")
    for rel, checks in manifest["files"].items():
        path = root / rel
        require(path.resolve().is_relative_to(root), f"Path outside worktree: {rel}")
        before = checks["before"]
        if before is None:
            require(not path.exists() and not path.is_symlink(), f"New file already exists: {rel}")
        else:
            require(path.is_file() and not path.is_symlink() and sha(path) == before, f"Preimage mismatch: {rel}")
    patch = str(KIT / "application.patch")
    subprocess.run(["git", "-C", str(root), "apply", "--check", patch], check=True)
    if check_only:
        print("WITNESS PATCH PREIMAGE AND APPLY CHECK: PASS")
        return
    subprocess.run(["git", "-C", str(root), "apply", patch], check=True)
    for rel, checks in manifest["files"].items():
        require(sha(root / rel) == checks["after"], f"Patched checksum mismatch: {rel}")
    subprocess.run(["git", "-C", str(root), "diff", "--check"], check=True)
    print(json.dumps({"revision": expected_revision, "branch": BRANCH,
                      "files_verified": len(manifest["files"]), "applied": True,
                      "committed": False, "live_execution_authorized": False}, indent=2))
    print("WITNESS INTEGRATION PATCH: PASS")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--application-root", type=Path, required=True)
    p.add_argument("--expected-revision", required=True)
    p.add_argument("--check-only", action="store_true")
    a = p.parse_args()
    apply(a.application_root, a.expected_revision, check_only=a.check_only)
