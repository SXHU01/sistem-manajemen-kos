
# -*- coding: utf-8 -*-
"""Instalasi, backup harian, dan data awal KosManage.

Data contoh (fixture demo) konsisten dengan Design System v2.4.
Fixture hanya dijalankan secara eksplisit, bukan otomatis saat aplikasi
pertama kali dijalankan di database produksi.
"""

import os
import sqlite3
import streamlit as st

from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from database import models as M
from utils.format import awal_bulan, hari_ini, tambah_bulan


# ============================================================
# KONFIGURASI DIREKTORI
# ============================================================

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJECT_DIR, "data")
BACKUP_DIR = os.path.join(PROJECT_DIR, "backups")
DB_FILE = os.path.join(DATA_DIR, "kosmanage.db")


# ============================================================
# KONFIGURASI SECRETS
# ============================================================

def ambil_secret(nama: str):
    """Ambil konfigurasi dari environment variable atau Streamlit Secrets."""

    nilai = os.getenv(nama)

    if nilai:
        return nilai

    try:
        return st.secrets.get(nama)
    except Exception:
        return None


# ============================================================
# DATABASE ENGINE
# ============================================================

def buat_engine(db_url: str | None = None) -> Engine:
    """
    Membuat database engine.

    - Lokal tanpa DATABASE_URL: SQLite.
    - Online dengan DATABASE_URL: PostgreSQL (Neon).
    - Unit test: SQLite in-memory dengan StaticPool.
    """

    if db_url is None:
        db_url = ambil_secret("DATABASE_URL")

    # Jika DATABASE_URL tidak tersedia, gunakan SQLite lokal.
    if not db_url:
        os.makedirs(DATA_DIR, exist_ok=True)
        db_url = f"sqlite:///{DB_FILE}"

    # Normalisasi URL PostgreSQL jika menggunakan format postgres://.
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    # Database SQLite.
    if db_url.startswith("sqlite"):
        if db_url.endswith(":memory:"):
            return create_engine(
                db_url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )

        return create_engine(
            db_url,
            connect_args={"check_same_thread": False},
        )

    # Database PostgreSQL, termasuk Neon.
    return create_engine(
        db_url,
        pool_pre_ping=True,
        pool_recycle=300,
    )


def buat_sesi(engine: Engine) -> sessionmaker:
    """Membuat session factory SQLAlchemy."""

    return sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )


# ============================================================
# BACKUP HARIAN
# ============================================================

def backup_harian(
    engine: Engine,
    hari: date | None = None,
) -> str | None:
    """
    Backup harian khusus SQLite.

    PostgreSQL/Neon tidak menggunakan backup file lokal.
    Backup SQLite dilakukan menggunakan sqlite3 backup API
    agar lebih aman ketika database sedang digunakan.
    """

    if engine.dialect.name != "sqlite":
        return None

    raw = engine.url.database

    if not raw or raw == ":memory:":
        return None

    if not os.path.exists(raw):
        return None

    os.makedirs(BACKUP_DIR, exist_ok=True)

    hari = hari or hari_ini()

    target = os.path.join(
        BACKUP_DIR,
        f"kosmanage-{hari.isoformat()}.db",
    )

    # Hindari membuat backup berulang pada hari yang sama.
    if not os.path.exists(target):
        with sqlite3.connect(raw) as sumber:
            with sqlite3.connect(target) as tujuan:
                sumber.backup(tujuan)

    # Pertahankan maksimal 30 backup terakhir.
    cadangan = sorted(
        nama
        for nama in os.listdir(BACKUP_DIR)
        if nama.startswith("kosmanage-") and nama.endswith(".db")
    )

    for nama_lama in cadangan[:-30]:
        os.remove(os.path.join(BACKUP_DIR, nama_lama))

    return target


# ============================================================
# SEED DATA
# ============================================================

HARGA_STANDAR = 1_500_000
HARGA_SUITE_GM = 2_000_000
HARGA_SUITE_WC = 2_100_000


def seed_admin(sess: Session):
    """Membuat admin awal dari environment atau Streamlit Secrets."""

    import bcrypt

    username = ambil_secret("KOSMANAGE_ADMIN_USER")
    password = ambil_secret("KOSMANAGE_ADMIN_PASS")

    if not username or not password:
        raise ValueError(
            "Konfigurasi akun admin belum tersedia. "
            "Atur KOSMANAGE_ADMIN_USER dan KOSMANAGE_ADMIN_PASS."
        )

    hash_ = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(),
    ).decode("utf-8")

    sess.add(
        M.Admin(
            username=username,
            password_hash=hash_,
        )
    )


def seed_fixture(sess: Session):
    """
    Memasukkan data contoh KosManage.

    Fungsi ini hanya dijalankan secara eksplisit untuk kebutuhan
    pengembangan atau pengujian, bukan otomatis di produksi.
    """

    today = hari_ini()
    m0 = awal_bulan(today)
    m1 = tambah_bulan(m0, -1)
    m2 = tambah_bulan(m0, -2)

    # --------------------------------------------------------
    # PROPERTI
    # --------------------------------------------------------

    gm = M.Properti(
        nama="Griya Melati",
        alamat="Jl. Melati No. 12, Bandung",
        warna="espresso",
    )

    wc = M.Properti(
        nama="Wisma Cendana",
        alamat="Jl. Cendana No. 8, Bandung",
        warna="amber",
    )

    sess.add_all([gm, wc])
    sess.flush()

    # --------------------------------------------------------
    # KAMAR
    # --------------------------------------------------------

    kamar = {}

    for no in range(101, 113):
        suite = no == 108

        kamar[f"GM{no}"] = M.Kamar(
            properti_id=gm.id,
            nomor=str(no),
            tipe="Suite" if suite else "Standar",
            harga_sewa=HARGA_SUITE_GM if suite else HARGA_STANDAR,
            perbaikan=suite,
        )

    for no in range(201, 213):
        suite = no == 205

        kamar[f"WC{no}"] = M.Kamar(
            properti_id=wc.id,
            nomor=str(no),
            tipe="Suite" if suite else "Standar",
            harga_sewa=HARGA_SUITE_WC if suite else HARGA_STANDAR,
        )

    sess.add_all(kamar.values())
    sess.flush()

    # --------------------------------------------------------
    # PENGHUNI
    # --------------------------------------------------------

    def peng(nama, no, prop_kode):
        urut = int(no)

        return M.Penghuni(
            nama=nama,
            telepon=(
                f"0812-{prop_kode}{urut:04d}"
                .replace("GM", "10")
                .replace("WC", "20")
            ),
            nomor_identitas=(
                f"327{prop_kode == 'WC' and 2 or 1}{urut:012d}"
            ),
            catatan="",
        )

    daftar_gm = [
        ("Andi Wijaya", "101"),
        ("Bagas Darmawan", "103"),
        ("Dewi Anggraini", "104"),
        ("Citra Lestari", "105"),
        ("Eko Prasetyo", "106"),
        ("Fajar Nugroho", "107"),
        ("Hendra Gunawan", "109"),
        ("Indah Permata", "110"),
        ("Joko Susilo", "111"),
        ("Kartika Sari", "112"),
    ]

    daftar_wc = [
        ("Lukman Hakim", "201"),
        ("Maya Putri", "202"),
        ("Budi Santoso", "203"),
        ("Gita Ramadhani", "205"),
        ("Nadia Rahma", "206"),
        ("Oscar Pratama", "207"),
        ("Putri Amelia", "208"),
        ("Qori Ananda", "209"),
        ("Rizky Maulana", "211"),
        ("Sari Wulandari", "212"),
    ]

    penghuni = {}

    for nama, no in daftar_gm:
        penghuni[nama] = peng(nama, no, "GM")

    for nama, no in daftar_wc:
        penghuni[nama] = peng(nama, no, "WC")

    sess.add_all(penghuni.values())
    sess.flush()

    # --------------------------------------------------------
    # PENYEWAAN
    # --------------------------------------------------------

    def sewa(kamar_kunci, penghuni_nama, jt_hari=12):
        k = kamar[kamar_kunci]

        return M.Penyewaan(
            kamar_id=k.id,
            penghuni_id=penghuni[penghuni_nama].id,
            mulai=m2,
            akhir_rencana=None,
            harga_sewa_bulan=k.harga_sewa,
            jatuh_tempo_hari=jt_hari,
            catatan_deposit=(
                "Deposit Rp 500.000"
                if penghuni_nama == "Andi Wijaya"
                else ""
            ),
        )

    sewa_map = {
        "Andi Wijaya": sewa("GM101", "Andi Wijaya"),
        "Bagas Darmawan": sewa("GM103", "Bagas Darmawan"),
        "Dewi Anggraini": sewa("GM104", "Dewi Anggraini"),
        "Citra Lestari": sewa("GM105", "Citra Lestari"),
        "Eko Prasetyo": sewa("GM106", "Eko Prasetyo"),
        "Fajar Nugroho": sewa("GM107", "Fajar Nugroho"),
        "Hendra Gunawan": sewa("GM109", "Hendra Gunawan"),
        "Indah Permata": sewa("GM110", "Indah Permata"),
        "Joko Susilo": sewa("GM111", "Joko Susilo"),
        "Kartika Sari": sewa("GM112", "Kartika Sari"),
        "Lukman Hakim": sewa("WC201", "Lukman Hakim"),
        "Maya Putri": sewa("WC202", "Maya Putri"),
        "Budi Santoso": sewa("WC203", "Budi Santoso"),
        "Gita Ramadhani": sewa(
            "WC205", "Gita Ramadhani", jt_hari=14
        ),
        "Nadia Rahma": sewa("WC206", "Nadia Rahma"),
        "Oscar Pratama": sewa("WC207", "Oscar Pratama"),
        "Putri Amelia": sewa("WC208", "Putri Amelia"),
        "Qori Ananda": sewa("WC209", "Qori Ananda"),
        "Rizky Maulana": sewa("WC211", "Rizky Maulana"),
        "Sari Wulandari": sewa("WC212", "Sari Wulandari"),
    }

    sess.add_all(sewa_map.values())
    sess.flush()

    # --------------------------------------------------------
    # TAGIHAN
    # --------------------------------------------------------

    def tagihan(nama, periode):
        s = sewa_map[nama]

        jt = tambah_bulan(
            periode,
            1,
        ).replace(day=s.jatuh_tempo_hari)

        return M.Tagihan(
            penyewaan_id=s.id,
            periode=periode,
            jatuh_tempo=jt,
            total=s.harga_sewa_bulan,
        )

    tag = {}

    for nama in ("Hendra Gunawan", "Indah Permata"):
        tag[f"{nama}|Sep"] = tagihan(nama, m2)

    for nama in sewa_map:
        tag[f"{nama}|Okt"] = tagihan(nama, m1)
        tag[f"{nama}|Nov"] = tagihan(nama, m0)

    sess.add_all(tag.values())
    sess.flush()

    # --------------------------------------------------------
    # PEMBAYARAN
    # --------------------------------------------------------

    def bayar(
        nama,
        periode_label,
        nominal,
        tgl,
        metode="Tunai",
        catatan="",
    ):
        t = tag[f"{nama}|{periode_label}"]

        return M.Pembayaran(
            tagihan_id=t.id,
            tanggal_bayar=tgl,
            nominal=nominal,
            metode=metode,
            catatan=catatan,
            status="Valid",
        )

    # Pembayaran September.

    sess.add(
        bayar(
            "Hendra Gunawan",
            "Sep",
            1_500_000,
            m2.replace(day=28),
            "Tunai",
        )
    )

    sess.add(
        bayar(
            "Indah Permata",
            "Sep",
            1_500_000,
            m2.replace(day=25),
            "Transfer",
        )
    )

    # Pembayaran Oktober.

    okt = [day for day in range(1, 29)]

    pembayaran_okt = [
        ("Andi Wijaya", 1_500_000, okt[9], "Transfer"),
        ("Bagas Darmawan", 1_500_000, 9, "Tunai"),
        ("Dewi Anggraini", 1_500_000, 11, "Transfer"),
        ("Eko Prasetyo", 1_500_000, 7, "Tunai"),
        ("Fajar Nugroho", 1_500_000, 6, "Transfer"),
        ("Indah Permata", 1_500_000, 12, "Tunai"),
        ("Joko Susilo", 300_000, 20, "Tunai"),
        ("Kartika Sari", 600_000, 19, "Transfer"),
        ("Lukman Hakim", 1_050_000, 21, "Transfer"),
        ("Maya Putri", 1_500_000, 15, "Tunai"),
        ("Putri Amelia", 1_200_000, 16, "Transfer"),
        ("Budi Santoso", 1_500_000, 8, "Tunai"),
        ("Nadia Rahma", 1_500_000, 9, "Transfer"),
        ("Oscar Pratama", 1_500_000, 13, "Tunai"),
        ("Qori Ananda", 1_500_000, 10, "Transfer"),
        ("Rizky Maulana", 1_500_000, 14, "Tunai"),
        ("Sari Wulandari", 1_500_000, 18, "Transfer"),
    ]

    for nama, nominal, tanggal, metode in pembayaran_okt:
        sess.add(
            bayar(
                nama,
                "Okt",
                nominal,
                m1.replace(day=tanggal),
                metode,
                "Bayaran pertama" if nama == "Joko Susilo" else "",
            )
        )

    sess.add(
        bayar(
            "Gita Ramadhani",
            "Okt",
            600_000,
            m1.replace(day=28),
            "Tunai",
            "Bayaran pertama",
        )
    )

    # Pembayaran bulan berjalan.

    pembayaran_bulan_ini = [
        ("Andi Wijaya", "Nov", 750_000, 1, "Transfer", ""),
        ("Andi Wijaya", "Nov", 750_000, 8, "Tunai", ""),
        ("Fajar Nugroho", "Nov", 1_500_000, 5, "Transfer", ""),
        ("Citra Lestari", "Okt", 600_000, 2, "Tunai", ""),
        ("Citra Lestari", "Okt", 300_000, 7, "Tunai", ""),
        ("Hendra Gunawan", "Okt", 500_000, 3, "Tunai", ""),
        ("Hendra Gunawan", "Okt", 500_000, 8, "Transfer", ""),
        ("Hendra Gunawan", "Okt", 500_000, 14, "Tunai", ""),
        ("Joko Susilo", "Okt", 600_000, 5, "Transfer", ""),
        ("Joko Susilo", "Okt", 600_000, 12, "Tunai", ""),
        ("Kartika Sari", "Okt", 450_000, 6, "Tunai", ""),
        ("Kartika Sari", "Okt", 450_000, 13, "Transfer", ""),
        ("Nadia Rahma", "Nov", 900_000, 3, "Transfer", ""),
        ("Nadia Rahma", "Nov", 600_000, 10, "Tunai", ""),
        ("Qori Ananda", "Nov", 750_000, 6, "Transfer", ""),
        ("Qori Ananda", "Nov", 750_000, 12, "Tunai", ""),
        ("Budi Santoso", "Nov", 450_000, 4, "Tunai", ""),
        ("Budi Santoso", "Nov", 450_000, 9, "Transfer", ""),
        ("Gita Ramadhani", "Okt", 300_000, 11, "Tunai", "Menyusul"),
        ("Lukman Hakim", "Okt", 450_000, 10, "Transfer", ""),
        ("Putri Amelia", "Okt", 300_000, 9, "Tunai", ""),
    ]

    for nama, periode, nominal, tanggal, metode, catatan in pembayaran_bulan_ini:
        tanggal_aktual = min(tanggal, today.day)

        sess.add(
            bayar(
                nama,
                periode,
                nominal,
                m0.replace(day=tanggal_aktual),
                metode,
                catatan,
            )
        )

    # Pembayaran yang dibatalkan.

    eko_tag = tag["Eko Prasetyo|Nov"]

    sess.add(
        M.Pembayaran(
            tagihan_id=eko_tag.id,
            tanggal_bayar=m0.replace(day=min(3, today.day)),
            nominal=750_000,
            metode="Transfer",
            status="Dibatalkan",
            alasan_batal="Salah input nominal",
            dibatalkan_pada=None,
            dibatalkan_oleh="Admin",
        )
    )

    sess.flush()

    verifikasi_fixture(sess, today, m0)


# ============================================================
# VERIFIKASI FIXTURE
# ============================================================

def verifikasi_fixture(
    sess: Session,
    today: date,
    m0: date,
):
    """Memeriksa konsistensi data fixture."""

    tagihan = sess.scalars(select(M.Tagihan)).all()

    assert len(tagihan) == 42, (
        f"Jumlah tagihan {len(tagihan)} tidak sesuai dengan 42."
    )

    perhatian = [
        t for t in tagihan
        if M.status_tagihan(t, today) in ("Sebagian", "Menunggak")
    ]

    assert len(perhatian) == 3, (
        f"Jumlah tagihan perlu perhatian {len(perhatian)} tidak sesuai."
    )

    tunggakan = sum(
        M.sisa_tagihan(t)
        for t in tagihan
        if M.status_tagihan(t, today) == "Menunggak"
    )

    assert tunggakan == 1_800_000, (
        f"Total tunggakan {tunggakan} tidak sesuai."
    )

    pendapatan = sum(
        p.nominal
        for p in sess.scalars(select(M.Pembayaran)).all()
        if p.status == "Valid" and p.tanggal_bayar >= m0
    )

    assert pendapatan == 12_450_000, (
        f"Pendapatan bulan berjalan {pendapatan} tidak sesuai."
    )

    kamar = sess.scalars(select(M.Kamar)).all()

    st_gm = [
        M.status_kamar(k, today)
        for k in kamar
        if k.properti.nama == "Griya Melati"
    ]

    st_wc = [
        M.status_kamar(k, today)
        for k in kamar
        if k.properti.nama == "Wisma Cendana"
    ]

    assert (
        st_gm.count("Terisi") == 10
        and st_gm.count("Perbaikan") == 1
        and st_gm.count("Kosong") == 1
    )

    assert (
        st_wc.count("Terisi") == 10
        and st_wc.count("Kosong") == 2
    )

    print(
        "Fixture OK: 42 tagihan, "
        "3 perlu perhatian, "
        "tunggakan Rp 1.800.000."
    )


# ============================================================
# INISIALISASI DATABASE
# ============================================================

def init_db(
    db_url: str | None = None,
) -> tuple[Engine, sessionmaker]:
    """
    Membuat tabel dan admin awal jika belum tersedia.

    Tidak memasukkan fixture demo secara otomatis.
    """

    engine = buat_engine(db_url)

    # Membuat tabel jika belum tersedia.
    M.Base.metadata.create_all(engine)

    factory = buat_sesi(engine)

    with factory() as sess:
        ada_admin = sess.scalar(
            select(M.Admin).limit(1)
        ) is not None

        if not ada_admin:
            seed_admin(sess)

        sess.commit()

    return engine, factory
