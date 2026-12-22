#!/usr/bin/env bash
# Reproduce every experiment: one job at a time with all threads (parallel jobs fight for a laptop's 4 cores).
# usage: PY=/path/to/python LOGS=dir bash context_engine/run_all.sh
export TF_CPP_MIN_LOG_LEVEL=3 PYTHONIOENCODING=utf8 PYTHONWARNINGS=ignore
mkdir -p "$LOGS"
run() { echo "$*"; }
{
  for m in gru transformer tcn; do echo "exp_context run $m"; done
  echo "exp_context run rules"
  for m in pool single gb; do echo "exp_context run $m"; done
  echo "exp_voice"; echo "exp_leak"
  for m in dnn_mfcc svm yamnet_mlp fusion cnn crnn rf gb; do echo "exp_events run $m"; done
  for a in no_prosody no_embedding ctx1 ctx5; do echo "exp_context run tcn $a 2"; done
} | xargs -P 1 -I{} bash -c 'n=$(echo "{}" | tr " " "_"); s=$SECONDS; "$PY" -m context_engine.{} > "$LOGS/$n.log" 2>&1; echo "$n exit $? $((SECONDS-s))s"'
