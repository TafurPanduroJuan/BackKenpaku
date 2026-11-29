"""Crea el conjunto reservado (holdout) de mensajes reales (30 filas).

Usa StratifiedGroupKFold(n_splits=2, shuffle=True, random_state=42) agrupando por id_conversacion
sobre ml_training/datos/chat_real_etiquetado.csv para seleccionar el fold de prueba.
"""
import argparse
import sys
from pathlib import Path

import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--origen",
        default=str(ROOT / "ml_training" / "datos" / "chat_real_etiquetado.csv"),
        help="Ruta al CSV con chats reales etiquetados.",
    )
    parser.add_argument(
        "--salida",
        default=str(ROOT / "ml_training" / "datos" / "holdout_real_30.csv"),
        help="Ruta donde se guardará el conjunto holdout.",
    )
    parser.add_argument(
        "--forzar",
        action="store_true",
        help="Sobrescribe el archivo de salida si ya existe.",
    )
    args = parser.parse_args()

    salida_path = Path(args.salida)
    if salida_path.exists() and not args.forzar:
        sys.exit(f"[ERROR] El archivo '{salida_path}' ya existe. Use --forzar para sobrescribir.")

    origen_path = Path(args.origen)
    if not origen_path.exists():
        sys.exit(f"[ERROR] No existe el archivo de origen '{origen_path}'.")

    df = pd.read_csv(origen_path)
    if "id_conversacion" not in df.columns or "intencion_gold" not in df.columns:
        sys.exit("[ERROR] El CSV de origen debe contener 'id_conversacion' e 'intencion_gold'.")

    sgkf = StratifiedGroupKFold(n_splits=2, shuffle=True, random_state=42)
    _, test_idx = next(sgkf.split(df, df["intencion_gold"], groups=df["id_conversacion"]))

    holdout_df = df.iloc[test_idx].copy()
    salida_path.parent.mkdir(parents=True, exist_ok=True)
    holdout_df.to_csv(salida_path, index=False)

    print(f"Conjunto holdout guardado exitosamente en: {salida_path}")
    print(f"Total de filas: {len(holdout_df)}")
    print("Distribución por clase (intencion_gold):")
    conteo = holdout_df["intencion_gold"].value_counts().sort_index().to_dict()
    for clase, cant in conteo.items():
        print(f"  Clase {clase}: {cant}")


if __name__ == "__main__":
    main()
