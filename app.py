import re
import streamlit as st
import pandas as pd
import plotly.express as px
from google.cloud import bigquery

st.set_page_config(page_title="Cash Out Dashboard", page_icon="📊", layout="wide")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
html, body, .stApp, .stApp p, .stApp h1, .stApp div.card {font-family:'Plus Jakarta Sans',sans-serif;}
.stApp {background:#F5F7FB; color:#0F172A;}
.block-container {padding:2.5rem 2rem;}
[data-testid="stSidebar"] {background:#FFF; border-right:1px solid #E8ECF3;}
[data-testid="stSidebar"] * {color:#334155;}
[data-testid="stSidebar"] [role="radiogroup"] label {width:100%; padding:11px 14px; border-radius:10px;}
[data-testid="stSidebar"] [role="radiogroup"] label > div:first-child {display:none;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {background:#EFF4FF;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) * {color:#2563EB; font-weight:700;}
.logo {width:120px; height:42px; border:2px dashed #CBD5E1; border-radius:8px; display:flex;
 align-items:center; justify-content:center; color:#94A3B8; font-size:12px; margin-bottom:18px;}
.card {background:#FFF; border:1px solid #E8ECF3; border-radius:14px; padding:20px; margin-bottom:8px;}
.blue {background:linear-gradient(135deg,#2563EB,#1D4ED8); border:0; color:#FFF;}
.label {font-size:13px; opacity:.7;}
.big {font-size:38px; font-weight:800; line-height:1.3; margin-top:22px;}
.mid {font-size:30px; font-weight:800;}
.small {font-size:12px; font-weight:500; opacity:.7; margin-left:8px;}
.bar {height:8px; background:#EEF1F6; border-radius:9px; overflow:hidden; margin:8px 0; display:flex;}
.row {display:flex; justify-content:space-between; padding:9px 0; border-bottom:1px solid #EEF1F6; font-size:13px;}
[data-testid="stHeader"] {background:#00529C;}
[data-testid="stHeader"]::before {content:"CRM BRI"; position:absolute; left:2rem; top:50%;
 transform:translateY(-50%); color:#FFF; font-size:20px; font-weight:800;}
[data-testid="stHeader"] * {color:#FFF;}
.block-container {padding-top:5rem;}
.stApp:has([data-testid="stSidebar"][aria-expanded="false"]) [data-testid="stHeader"]::before {left:4.5rem;}
.block-container {padding-top:4.5rem !important;}
.stApp h1 {padding-top:0; font-size:32px;}
.stApp h1 a {display:none;}
</style>""", unsafe_allow_html=True)

PROJECT = "polar-processor-466716-d0"
TABEL = f"{PROJECT}.dashboard_analitik.cashout"
BULAN = ["Semua", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
         "Agustus", "September", "Oktober", "November", "Desember"]
NAMA = {"Jam Capture": "waktu_capture", "Regional Office": "regional", "Branch Office": "cabang",
        "Pengelola CPC": "pengelola", "Time Plan": "waktu_plan", "Time Replenish": "waktu_replenish",
        "Saldo Saat Plan": "saldo_plan", "Limit Saat Plan": "limit_plan",
        "% Saldo Saat Plan": "persen_saldo_plan"}


def klien():
    import json
    from google.oauth2 import service_account
    info = json.loads(st.secrets["gcp_json"])
    kred = service_account.Credentials.from_service_account_info(info)
    return bigquery.Client(project=PROJECT, credentials=kred)


def query(sql):
    return klien().query(sql).to_dataframe(create_bqstorage_client=False)


@st.cache_data(ttl=600)
def ambil_data():
    df = query(f"SELECT waktu_capture, tid, regional, cabang, lokasi, pengelola, analisa FROM `{TABEL}`")
    w = pd.to_datetime(df["waktu_capture"])
    df["waktu_capture"] = w.dt.tz_localize(None) if w.dt.tz is not None else w
    df["pengelola"] = df["pengelola"].fillna("(kosong)")
    return df


def nama_kolom(c):
    c = c.strip()
    if c in NAMA:
        return NAMA[c]
    if not c or c.startswith("Unnamed"):
        return "kolom_kosong"
    return re.sub(r"[^a-z0-9]+", "_", c.lower().replace("%", "persen ")).strip("_")


def waktu(x):
    for f in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y_%H:%M", "%d/%m/%Y", "%Y-%m-%d"):
        t = pd.to_datetime(x, format=f, errors="coerce")
        if pd.notna(t):
            return t
    serial = float(x.replace(",", "."))
    return (pd.Timestamp("1899-12-30") + pd.to_timedelta(serial, unit="D")).round("min")


def ubah(x, tipe):
    if tipe in ("TIMESTAMP", "DATETIME"):
        return waktu(x).strftime("%Y-%m-%d %H:%M:%S")
    if tipe == "DATE":
        return waktu(x).strftime("%Y-%m-%d")
    if tipe == "TIME":
        return x if x.count(":") == 2 else x + ":00"
    if tipe in ("INTEGER", "INT64"):
        if re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", x):
            x = x.replace(".", "")
        n = float(x)
        if n != int(n):
            raise ValueError
        return int(n)
    if tipe in ("FLOAT", "FLOAT64", "NUMERIC"):
        persen = x.endswith("%")
        x = x.rstrip("%")
        if "," in x or x.count(".") > 1:
            x = x.replace(".", "").replace(",", ".")
        return round(float(x) / (100 if persen else 1), 4)
    return x


def siapkan(file, schema):
    d = pd.read_csv(file, dtype=str, keep_default_na=False, sep=None, engine="python")
    d.columns = [nama_kolom(c) for c in d.columns]
    kurang = {"waktu_capture", "tid", "analisa"} - set(d.columns)
    if kurang:
        raise ValueError(f"Kolom wajib tidak ada: {', '.join(kurang)}")
    rows = []
    for i, r in enumerate(d.to_dict("records"), start=2):
        baru = {}
        for f in schema:
            x = str(r.get(f.name, "")).strip()
            if x:
                try:
                    baru[f.name] = ubah(x, f.field_type)
                except (ValueError, OverflowError):
                    raise ValueError(f"Baris {i}, kolom {f.name}: '{x}' tidak terbaca")
        if all(k in baru for k in ("waktu_capture", "tid", "analisa")):
            rows.append(baru)
    return rows


def kunci(tid, w):
    return f"{tid}|{pd.Timestamp(w):%Y-%m-%d %H:%M:%S}"


def kartu(df):
    total = len(df)
    hitung = df["analisa"].value_counts()
    isi = [("Total cash out", total)] + [(k.title(), int(v)) for k, v in hitung.head(4).items()]
    for i, (kol, (judul, angka)) in enumerate(zip(st.columns(5), isi)):
        kol.markdown(f'<div class="card {"blue" if i == 0 else ""}"><div class="label">{judul}</div>'
                     f'<div class="mid">{angka}</div><div class="label">{angka / total:.1%}</div></div>',
                     unsafe_allow_html=True)


WARNA = {"LATE PLAN": "#2563EB", "TIDAK TERPREDIKSI": "#F59E0B", "INDIKASI KASET": "#EF4444",
         "CASH SUPPLY": "#10B981", "PLANNING DIGESER CABANG": "#8B5CF6", "REVIEW OPS": "#64748B"}


def grafik(fig, judul, tinggi=400):
    fig.update_layout(height=tinggi, paper_bgcolor="white", plot_bgcolor="white",
                      font=dict(family="Plus Jakarta Sans, sans-serif", color="#475569", size=12),
                      margin=dict(l=10, r=20, t=10, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None))
    fig.update_xaxes(automargin=True, showgrid=False, title=None)
    fig.update_yaxes(automargin=True, title=None, zeroline=False)
    with st.container(border=True):
        st.markdown(f"**{judul}**")
        st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar": False})


def tren(df):
    hari = df["waktu_capture"].dt.normalize()
    t = df.groupby([hari, "analisa"]).size().reset_index(name="jumlah").sort_values("waktu_capture")
    t["tanggal"] = t["waktu_capture"].dt.strftime("%d/%m")
    urut = t["tanggal"].drop_duplicates().tolist()
    fig = px.bar(t, x="tanggal", y="jumlah", color="analisa", color_discrete_map=WARNA,
                 category_orders={"tanggal": urut, "analisa": list(WARNA)})
    total = t.groupby("tanggal", sort=False)["jumlah"].sum()
    fig.add_scatter(x=total.index, y=total.values, text=total.values, mode="text",
                    textposition="top center", showlegend=False, hoverinfo="skip",
                    cliponaxis=False)
    fig.update_layout(barmode="stack", bargap=0.35, barcornerradius=4)
    fig.update_xaxes(type="category")
    fig.update_yaxes(gridcolor="#EEF1F6", range=[0, total.max() * 1.15])
    grafik(fig, "Tren cash out harian")


def komposisi(df):
    k = df["analisa"].value_counts().rename_axis("analisa").reset_index(name="jumlah")
    fig = px.pie(k, names="analisa", values="jumlah", hole=0.68, color="analisa",
                 color_discrete_map=WARNA)
    fig.update_traces(textinfo="percent", textposition="inside", sort=False,
                      insidetextorientation="horizontal")
    fig.update_layout(uniformtext_minsize=11, uniformtext_mode="hide")
    fig.add_annotation(text=f"<b>{len(df)}</b><br>cash out", showarrow=False, font_size=18)
    grafik(fig, "Komposisi penyebab")


def peringkat(df, kolom, judul):
    r = df[kolom].value_counts().head(10).rename_axis(kolom).reset_index(name="jumlah")
    fig = px.bar(r, y=kolom, x="jumlah", orientation="h", text="jumlah")
    fig.update_traces(marker_color="#2563EB", textposition="outside", cliponaxis=False)
    fig.update_layout(barcornerradius=4)
    fig.update_yaxes(categoryorder="total ascending")
    fig.update_xaxes(visible=False)
    grafik(fig, judul)


def tabel(df):
    st.dataframe(df.sort_values("waktu_capture"), use_container_width=True, hide_index=True)


def cek_kosong(df):
    if df.empty:
        st.info("Tidak ada data pada pilihan ini.")
        st.stop()


def ingat(kunci_pilihan, awal, boleh=None):
    # simpan pilihan walaupun pindah menu
    nilai = st.session_state.get(kunci_pilihan, awal)
    if boleh is not None and nilai not in boleh:
        nilai = awal
    st.session_state[kunci_pilihan] = nilai


# dijalankan di semua menu supaya pilihan tidak terhapus
for k in ("tahun", "bulan", "dari", "sampai", "pengelola"):
    if k in st.session_state:
        st.session_state[k] = st.session_state[k]

with st.sidebar:
    st.markdown('<div class="logo">LOGO</div>', unsafe_allow_html=True)
    menu = st.radio("Menu", ["Overview", "Detail Harian", "Per Pengelola CPC", "Update Data"],
                    label_visibility="collapsed")
    if st.button("Muat ulang data"):
        st.cache_data.clear()
        st.rerun()

st.title(menu)

if menu == "Update Data":
    st.write("Upload CSV hasil download tab OUT. Baris dengan TID dan jam capture "
             "yang sudah ada akan dilewati.")
    file = st.file_uploader("File CSV", type="csv")
    if file:
        try:
            rows = siapkan(file, klien().get_table(TABEL).schema)
            lama = query(f"SELECT tid, waktu_capture FROM `{TABEL}`")
            ada = {kunci(t, w) for t, w in zip(lama["tid"], lama["waktu_capture"])}
            baru = []
            for r in rows:
                k = kunci(r["tid"], r["waktu_capture"])
                if k not in ada:
                    ada.add(k)
                    baru.append(r)
            st.write(f"Terbaca {len(rows)} baris, **{len(baru)} baris baru**.")
            if baru:
                st.dataframe(pd.DataFrame(baru).head(10), hide_index=True)
                if st.button("Tambahkan ke BigQuery", type="primary"):
                    cfg = bigquery.LoadJobConfig(schema=klien().get_table(TABEL).schema,
                                                 write_disposition="WRITE_APPEND")
                    klien().load_table_from_json(baru, TABEL, job_config=cfg).result()
                    st.cache_data.clear()
                    st.success(f"{len(baru)} baris berhasil ditambahkan.")
        except Exception as e:
            st.error(f"Gagal: {e}")
    st.stop()

data = ambil_data()
cek_kosong(data)

if menu == "Overview":
    tahun_list = sorted({2025, 2026, 2027} | set(data["waktu_capture"].dt.year.dropna().astype(int)))
    akhir = data["waktu_capture"].max()
    a, b, _ = st.columns([1, 1, 3])
    ingat("tahun", int(akhir.year), tahun_list)
    ingat("bulan", BULAN[akhir.month], BULAN)
    tahun = a.selectbox("Tahun", tahun_list, key="tahun")
    bulan = b.selectbox("Bulan", BULAN, key="bulan")
    df = data[data["waktu_capture"].dt.year == tahun]
    if bulan != "Semua":
        df = df[df["waktu_capture"].dt.month == BULAN.index(bulan)]
    cek_kosong(df)
    kartu(df)
    tren(df)
    kiri, kanan = st.columns(2)
    with kiri:
        komposisi(df)
    with kanan:
        peringkat(df, "pengelola", "10 pengelola CPC terbanyak")

elif menu == "Detail Harian":
    awal, akhir = data["waktu_capture"].min().date(), data["waktu_capture"].max().date()
    ingat("dari", awal)
    ingat("sampai", akhir)
    for k in ("dari", "sampai"):
        st.session_state[k] = min(max(st.session_state[k], awal), akhir)
    a, b, _ = st.columns([1, 1, 3])
    dari = a.date_input("Dari tanggal", key="dari", min_value=awal, max_value=akhir, format="DD/MM/YYYY")
    sampai = b.date_input("Sampai tanggal", key="sampai", min_value=awal, max_value=akhir, format="DD/MM/YYYY")
    if dari > sampai:
        st.warning("Tanggal awal tidak boleh setelah tanggal akhir.")
        st.stop()
    hari = data["waktu_capture"].dt.date
    df = data[(hari >= dari) & (hari <= sampai)]
    cek_kosong(df)
    kartu(df)
    tren(df)
    tabel(df)

else:
    r = data.groupby(["pengelola", "analisa"]).size().reset_index(name="jumlah")
    fig = px.bar(r, y="pengelola", x="jumlah", color="analisa", orientation="h",
                 color_discrete_map=WARNA, category_orders={"analisa": list(WARNA)})
    fig.update_layout(barmode="stack", bargap=0.3)
    fig.update_yaxes(categoryorder="total ascending", dtick=1)
    fig.update_xaxes(gridcolor="#EEF1F6")
    grafik(fig, "Cash out per pengelola CPC", max(400, 28 * r["pengelola"].nunique() + 100))
    st.dataframe(pd.crosstab(data["pengelola"], data["analisa"], margins=True, margins_name="Total"),
                 use_container_width=True)
    daftar = sorted(data["pengelola"].unique())
    ingat("pengelola", daftar[0], daftar)
    pilih = st.selectbox("Lihat detail pengelola", daftar, key="pengelola")
    df = data[data["pengelola"] == pilih]
    kartu(df)
    tabel(df)
