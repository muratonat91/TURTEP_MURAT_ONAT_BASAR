"""Bilimsel hesaplar (SciPy / scikit-learn):

1. surus_hizlari     : her sürüşün gerçek hızı = parkur uzunluğu / sürüş süresi (cm/sn).
2. tekrarlanabilirlik: aynı hızdaki sürüşler arasında normal yol std(az) değerleri
                       Kruskal-Wallis H testi ile karşılaştırılır (p > 0,05 -> anlamlı fark yok).
3. knn_k_secimi      : K-NN komşu sayısı (k = 1, 3, 5, 7) yalnızca EĞİTİM sürüşleri üzerinde,
                       sürüş bazında çapraz doğrulama ile seçilir. Test sürüşleri seçime karışmaz.
"""
import numpy as np
import pandas as pd
from scipy.stats import kruskal
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold

import ayarlar as A


# --- 1. Hız (cm/sn) ---
def surus_hizlari(suruslar) -> tuple[pd.DataFrame, pd.DataFrame]:
    """suruslar: [(df, etiket, bilgi), ...]
    Döndürür: (sürüş başına tablo, hız seviyesi başına özet tablo)."""
    satirlar = []
    for df, _, b in suruslar:
        sure_s = (df["t_ms"].iloc[-1] - df["t_ms"].iloc[0]) / 1000
        satirlar.append({"run_id": b["run_id"], "parkur": b["parkur"], "hiz": b["hiz"],
                         "pwm": A.HIZ_PWM.get(b["hiz"]), "sure_s": round(sure_s, 2),
                         "hiz_cm_sn": round(A.PARKUR_CM / sure_s, 2) if sure_s > 0 else np.nan})
    tablo = pd.DataFrame(satirlar)
    if tablo.empty:
        return tablo, tablo
    ozet = (tablo.groupby("hiz")
            .agg(pwm=("pwm", "first"), surus=("run_id", "count"),
                 ort_sure_s=("sure_s", "mean"), ort_cm_sn=("hiz_cm_sn", "mean"),
                 ss_cm_sn=("hiz_cm_sn", "std"), min_cm_sn=("hiz_cm_sn", "min"),
                 maks_cm_sn=("hiz_cm_sn", "max"))
            .reset_index().round(2))
    return tablo, ozet


# --- 2. Sürüşler arası fark testi (Kruskal-Wallis) ---
def tekrarlanabilirlik(pencereler: pd.DataFrame) -> pd.DataFrame:
    """Her hız ve parkur tipi için: normal yol pencerelerinin std(az) değerleri
    sürüşlere göre gruplanır ve Kruskal-Wallis H testi uygulanır.
    H0: Sürüşlerin dağılımları aynıdır (ölçüm tekrarlanabilir)."""
    normal = pencereler[pencereler["sinif"] == "normal"]
    satirlar = []
    for (hiz, parkur), g in normal.groupby(["hiz", "parkur"]):
        gruplar = [s["std_az"].to_numpy() for _, s in g.groupby("run_id") if len(s) >= 2]
        satir = {"hiz": int(hiz), "parkur": parkur, "surus": len(gruplar),
                 "pencere": int(sum(len(x) for x in gruplar)),
                 "medyan_std_az": round(float(g["std_az"].median()), 5),
                 "H": np.nan, "p": np.nan, "sonuc": "test için en az 2 sürüş gerekli"}
        if len(gruplar) >= 2:
            H, p = kruskal(*gruplar)
            satir.update(H=round(float(H), 3), p=round(float(p), 4),
                         sonuc=("anlamlı fark yok (tekrarlanabilir)" if p > A.ANLAMLILIK
                                else "anlamlı fark var"))
        satirlar.append(satir)
    return pd.DataFrame(satirlar)


# --- 3. K-NN için k seçimi ---
def knn_k_secimi(egitim_kumeleri: list[pd.DataFrame], model_kur, oznitelikler) -> tuple[int, pd.DataFrame]:
    """egitim_kumeleri: her hız için eğitim pencereleri.
    Her k için, her hızda sürüş bazında GroupKFold çapraz doğrulama yapılır;
    tüm hızların tahminleri birleştirilip makro F1 hesaplanır. En yüksek F1 veren k seçilir
    (eşitlikte küçük k)."""
    satirlar = []
    for k in A.KNN_K_ADAYLARI:
        gercek, tahmin = [], []
        for eg in egitim_kumeleri:
            gruplar = eg["run_id"].to_numpy()
            n = min(5, len(np.unique(gruplar)))
            if n < 2:
                continue
            for tr, te in GroupKFold(n_splits=n).split(eg, groups=gruplar):
                a, b = eg.iloc[tr], eg.iloc[te]
                if len(a) <= k:
                    continue
                m = model_kur(k).fit(a[oznitelikler], a["sinif"])
                gercek += list(b["sinif"]); tahmin += list(m.predict(b[oznitelikler]))
        f1 = f1_score(gercek, tahmin, labels=A.SINIFLAR, average="macro",
                      zero_division=0) if gercek else np.nan
        satirlar.append({"k": k, "cd_pencere": len(gercek), "cd_f1": round(float(f1), 4)})
    tablo = pd.DataFrame(satirlar)
    gecerli = tablo.dropna(subset=["cd_f1"])
    secilen = int(gecerli.sort_values(["cd_f1", "k"], ascending=[False, True])["k"].iloc[0]) \
        if not gecerli.empty else A.KNN_K
    tablo["secildi"] = tablo["k"] == secilen
    return secilen, tablo
