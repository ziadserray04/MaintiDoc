"""Benchmark d'inférence du VLM (Qwen2.5-VL-7B-Instruct) : plusieurs configurations de précision/quantification. À lancer sur GPU (Colab T4).
Pour chaque configuration : exécute les 15 scénarios via scripts/evaluer_agent.py --backend qwen, relève latences médiane/p95 et pic de
mémoire GPU (nvidia-smi échantillonné toutes les 0,5 s), puis ajoute les lignes à eval/benchmark_outils.csv.
Usage : python scripts/benchmark_vlm.py --configs int4 int8 fp16 --embedding bge-m3 --encoder siglip2"""
import argparse, csv, json, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLS = ["Composant", "Option", "Qualité", "Temps", "Mémoire", "Licence", "Décision"]
LICENCES = {"fp16": "Apache-2.0 (modèle, à confirmer sur la fiche Hugging Face)", "bf16": "Apache-2.0 (modèle, à confirmer sur la fiche Hugging Face)", "int4": "Apache-2.0 (modèle) + MIT (bitsandbytes)",
            "int8": "Apache-2.0 (modèle) + MIT (bitsandbytes)"}


def gpu_used_mb() -> int:
    try:
        return int(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=5).stdout.split()[0])
    except Exception:
        return -1


def run(cfg: str, args) -> dict:
    out = ROOT / "eval" / "resultats" / "l3_vlm" / cfg
    cmd = [sys.executable, str(ROOT / "scripts" / "evaluer_agent.py"), "--backend", "qwen", "--embedding", args.embedding,
           "--encoder", args.encoder, "--out", str(out), "--no-mlflow"] + ([] if cfg in ("fp16", "bf16") else ["--vlm-quantization", cfg])
    peak, stop = [0], threading.Event()

    def sample():
        while not stop.is_set():
            peak[0] = max(peak[0], gpu_used_mb()); time.sleep(0.5)
    th = threading.Thread(target=sample, daemon=True); th.start()
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    total = time.time() - t0
    stop.set(); th.join()
    if proc.returncode != 0:      # échec mesuré (ex. mémoire GPU insuffisante) : on le consigne, on ne l'efface pas
        last = [l for l in proc.stderr.strip().splitlines() if l.strip()][-1:] or ["erreur inconnue"]
        return {"config": cfg, "echec": last[0][:200], "duree_totale_s": round(total, 1), "gpu_pic_mb": peak[0]}
    s = json.loads((out / "synthese_agent.json").read_text(encoding="utf-8"))
    s.update(config=cfg, duree_totale_s=round(total, 1), gpu_pic_mb=peak[0])
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", nargs="+", default=["int4", "int8", "fp16"])
    ap.add_argument("--embedding", default="bge-m3")
    ap.add_argument("--encoder", default="siglip2")
    ap.add_argument("--csv", default=str(ROOT / "eval" / "benchmark_outils.csv"))
    args = ap.parse_args()
    base = ROOT / "eval" / "resultats" / "l3_vlm"
    base.mkdir(parents=True, exist_ok=True)
    res = []
    for c in args.configs:          # résultat écrit après CHAQUE config : une coupure de session ne perd plus rien
        res.append(run(c, args))
        (base / "benchmark_vlm.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[benchmark_vlm] {c} terminé", flush=True)
    with Path(args.csv).open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        for r in res:
            if r.get('echec'):
                w.writerow({'Composant': 'VLM de génération (Qwen2.5-VL-7B-Instruct)', 'Option': r['config'], 'Qualité': 'non mesurable : exécution en échec',
                            'Temps': f"échec après {r['duree_totale_s']} s", 'Mémoire': f"GPU pic {r['gpu_pic_mb']} Mo avant l'échec",
                            'Licence': LICENCES.get(r['config'], 'voir fiche modèle'), 'Décision': 'Écartée sur T4 : ' + r['echec']})
                continue
            w.writerow({"Composant": "VLM de génération (Qwen2.5-VL-7B-Instruct)", "Option": r["config"],
                        "Qualité": f"statuts corrects={r['taux_statuts_corrects']} ; citations conformes={r['taux_citations_valides']} ; outils corrects={r['taux_outils_corrects']} (15 scénarios)",
                        "Temps": f"médiane {r['latence_mediane_s']} s ; p95 {r['latence_p95_s']} s ; total {r['duree_totale_s']} s",
                        "Mémoire": f"GPU pic {r['gpu_pic_mb']} Mo", "Licence": LICENCES.get(r["config"], "voir fiche modèle"),
                        "Décision": "voir rapport (décision prise après lecture des mesures)"})
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
