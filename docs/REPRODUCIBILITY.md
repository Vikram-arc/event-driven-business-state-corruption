# Computational replay

Use Python 3.13.2 on macOS or Linux (the formal reconciler uses POSIX flock). Extract the three evidence archives into one parent directory. Verify SHA256SUMS before extraction and SHA256SUMS.public within formal-001 afterward. Preserve historical paths and manifests unchanged.

The author used existing research and analysis environments. Fresh installation and clean-machine replay have not been verified. The new formal wrapper exposes the previously exercised replay functions; it has not itself been exercised against the full archive.

From the source repository root, set EVIDENCE to the absolute extracted public-evidence-v1.0.0 directory. Create an environment outside the source and evidence trees:

```sh
python3.13 -m venv ../replay-env
../replay-env/bin/python -m pip install -r research/requirements-lock.txt -r research/analysis/formal-001/requirements-analysis-lock.txt
PY="$(cd ../replay-env/bin && pwd)/python"
RELEASE="$PWD"
"$PY" -B tools/replay_public_formal.py --evidence "$EVIDENCE" --output ../formal-replay-output
"$PY" -B tools/replay_public_witness.py --release "$RELEASE" --evidence "$EVIDENCE" --formal-research "$EVIDENCE/formal-001/research" --python "$PY" --output ../witness-replay-output
```

If dependency installation fails, retain the supplied historical locks and report the failure rather than silently substituting versions. Outputs must be new directories outside evidence. Expected formal result: 540 matching trials, six verdict comparisons and eleven checks per trial. Expected witness result: 90 reconciled records, 89 valid, one excluded; historical summary byte-identical. The witness driver applies the documented reporting correction in memory and excludes offline evaluation costs from case comparison. Its parent-process workspace guard is not an OS sandbox. No independent replication is claimed.

The Java application build uses Java 21 and Maven; Docker Compose is needed for live experiments, not intended for offline replay. Do not run campaign execution scripts to reproduce archived decisions.
