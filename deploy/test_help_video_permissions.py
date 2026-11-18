"""Linux/root regression test (WSL): real directory modes and an unprivileged reader."""
import os
from pathlib import Path
import subprocess
import tempfile


assert os.name == "posix" and os.geteuid() == 0, "Run in a disposable Linux/root test environment"
installer = Path(__file__).with_name("help-video-install.sh").read_text()
helper = installer.split("prepare_poster_directory() {", 1)[1].split("\n}", 1)[0]
# Exercise the shipped commands with the existing nobody test account, no sudo.
helper = helper.replace("sudo -u avfapp", "runuser -u nobody --")
helper = helper.replace("sudo ", "").replace("-o avfapp -g avfapp", "-o nobody -g nogroup")
with tempfile.TemporaryDirectory(prefix="avf-video-permissions-") as folder:
    root = Path(folder)
    root.chmod(0o755)
    parent = root / "static/images"
    parent.mkdir(parents=True)
    directory = parent / "help"
    for mode in (None, 0o700):
        if mode is not None:
            directory.chmod(mode)
        subprocess.run(["bash", "-eu", "-c", 'umask 077\napp="$1"\n' + helper, "test", str(root)], check=True)
        assert directory.stat().st_mode & 0o777 == 0o755
        subprocess.run(["runuser", "-u", "nobody", "--", "python3", "-c",
                        "import os,sys; list(os.scandir(sys.argv[1]))", str(directory)], check=True)
    poster = directory / "activation-poster.svg"
    poster.write_text("existing content")
    subprocess.run(["bash", "-eu", "-c", 'app="$1"\n' + helper, "test", str(root)], check=True)
    assert poster.read_text() == "existing content"
print("PASS: new directory, failed-deploy directory and repeated repair; unprivileged access verified.")
