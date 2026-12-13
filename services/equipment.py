
"""M6 Thiết bị, dừng máy và OEE."""

import pandas as pd

from db.database import execute, query_df
from services.common import minutes_between, to_dt


def record_downtime(
    ma_tb, bat_dau, ket_thuc, ma_nguyen_nhan,
    ma_lsx=None, ghi_chu=None
):
    """Ghi nhận một lần dừng máy."""

    tb = query_df(
        "SELECT ma_tb FROM thiet_bi WHERE ma_tb = ?",
        (ma_tb,)
    )
    if tb.empty:
        raise ValueError(f"Không tìm thấy thiết bị {ma_tb}.")

    reason = query_df(
        """
        SELECT ma_nguyen_nhan
        FROM nguyen_nhan_dung
        WHERE ma_nguyen_nhan = ?
        """,
        (ma_nguyen_nhan,)
    )
    if reason.empty:
        raise ValueError(f"Không tìm thấy nguyên nhân dừng {ma_nguyen_nhan}.")

    start = to_dt(bat_dau)
    end = to_dt(ket_thuc)

    if end <= start:
        raise ValueError("Thời điểm kết thúc phải sau thời điểm bắt đầu.")

    if ma_lsx:
        order = query_df(
            "SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?",
            (ma_lsx,)
        )
        if order.empty:
            raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}.")

    execute(
        """
        INSERT INTO dung_may (
            ma_tb, ma_lsx, thoi_diem_bat_dau,
            thoi_diem_ket_thuc, ma_nguyen_nhan, ghi_chu
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            ma_tb, ma_lsx, start.isoformat(sep=" "),
            end.isoformat(sep=" "), ma_nguyen_nhan, ghi_chu
        )
    )


def downtime_summary():
    """Tổng số phút dừng máy theo trạm và nguyên nhân."""

    df = query_df(
        """
        SELECT
            t.ma_tram,
            d.ma_nguyen_nhan,
            n.ten,
            d.thoi_diem_bat_dau,
            d.thoi_diem_ket_thuc
        FROM dung_may d
        JOIN thiet_bi t ON t.ma_tb = d.ma_tb
        JOIN nguyen_nhan_dung n
            ON n.ma_nguyen_nhan = d.ma_nguyen_nhan
        ORDER BY t.ma_tram, d.thoi_diem_bat_dau
        """
    )

    columns = ["ma_tram", "ma_nguyen_nhan", "ten", "phut"]

    if df.empty:
        return pd.DataFrame(columns=columns)

    df["phut"] = [
        minutes_between(a, b)
        for a, b in zip(
            df["thoi_diem_bat_dau"],
            df["thoi_diem_ket_thuc"]
        )
    ]

    return (
        df.groupby(
            ["ma_tram", "ma_nguyen_nhan", "ten"],
            as_index=False
        )["phut"]
        .sum()
        .round({"phut": 1})
    )


def _overlap(a0, a1, b0, b1):
    """Tính số phút giao nhau giữa hai khoảng thời gian."""

    s = max(to_dt(a0), to_dt(b0))
    e = min(to_dt(a1), to_dt(b1))

    return max(0.0, (e - s).total_seconds() / 60)


def calc_oee(ma_tram, tu, den):
    """Tính Availability, Performance, Quality và OEE cho một trạm."""

    start = to_dt(tu)
    end = to_dt(den)

    if end <= start:
        raise ValueError("Thời điểm kết thúc phải sau thời điểm bắt đầu.")

    station = query_df(
        "SELECT ma_tram FROM tram WHERE ma_tram = ?",
        (ma_tram,)
    )
    if station.empty:
        raise ValueError(f"Không tìm thấy trạm {ma_tram}.")

    total_minutes = (end - start).total_seconds() / 60

    downtime = query_df(
        """
        SELECT
            d.thoi_diem_bat_dau,
            d.thoi_diem_ket_thuc,
            n.nhom,
            n.anh_huong_oee
        FROM dung_may d
        JOIN thiet_bi t ON t.ma_tb = d.ma_tb
        JOIN nguyen_nhan_dung n
            ON n.ma_nguyen_nhan = d.ma_nguyen_nhan
        WHERE t.ma_tram = ?
        """,
        (ma_tram,)
    )

    planned_stop = 0.0
    availability_loss = 0.0

    for _, row in downtime.iterrows():
        overlap = _overlap(
            row["thoi_diem_bat_dau"],
            row["thoi_diem_ket_thuc"],
            start,
            end
        )

        group = str(row["nhom"] or "").strip().lower()
        impact = str(row["anh_huong_oee"] or "").strip().lower()

        # Dừng máy thuộc nhóm kế hoạch không tính vào thời gian kế hoạch.
        if "kế hoạch" in group or "ke hoach" in group:
            planned_stop += overlap

        # Dừng máy ảnh hưởng khả dụng làm giảm Availability.
        elif "khả dụng" in impact or "kha dung" in impact:
            availability_loss += overlap

    planned = max(0.0, total_minutes - planned_stop)
    run = max(0.0, planned - availability_loss)

    logs = query_df(
        """
        SELECT
            COALESCE(n.so_luong_dat, 0) AS so_luong_dat,
            COALESCE(n.so_luong_loi, 0) AS so_luong_loi,
            q.thoi_gian_chuan_phut
        FROM nhat_ky_cong_doan n
        JOIN lenh_san_xuat l ON l.ma_lsx = n.ma_lsx
        JOIN quy_trinh q
            ON q.ma_san_pham = l.ma_san_pham
            AND q.ma_tram = n.ma_tram
        WHERE n.ma_tram = ?
          AND n.thoi_diem_ket_thuc IS NOT NULL
          AND n.thoi_diem_ket_thuc >= ?
          AND n.thoi_diem_ket_thuc <= ?
        """,
        (
            ma_tram,
            start.isoformat(sep=" "),
            end.isoformat(sep=" ")
        )
    )

    if logs.empty:
        good = 0
        total = 0
        ideal = 0.0
    else:
        good = logs["so_luong_dat"].sum()
        total = (
            logs["so_luong_dat"] + logs["so_luong_loi"]
        ).sum()

        ideal = (
            (
                logs["so_luong_dat"] + logs["so_luong_loi"]
            ) * logs["thoi_gian_chuan_phut"]
        ).sum()

    A = run / planned if planned > 0 else 0.0
    P = min(ideal / run, 1.0) if run > 0 else 0.0
    Q = good / total if total > 0 else 0.0
    OEE = A * P * Q

    return {
        "ma_tram": ma_tram,
        "ke_hoach_phut": round(planned, 1),
        "dung_phut": round(availability_loss, 1),
        "A": round(A, 4),
        "P": round(P, 4),
        "Q": round(Q, 4),
        "OEE": round(OEE, 4)
    }


def oee_all(tu, den):
    """Tính OEE cho toàn bộ các trạm."""

    stations = query_df(
        """
        SELECT ma_tram
        FROM tram
        ORDER BY thu_tu_tren_day_chuyen
        """
    )

    if stations.empty:
        return pd.DataFrame(
            columns=[
                "ma_tram", "ke_hoach_phut", "dung_phut",
                "A", "P", "Q", "OEE"
            ]
        )

    return pd.DataFrame([
        calc_oee(ma_tram, tu, den)
        for ma_tram in stations["ma_tram"]
    ])


def production_window():
    """Lấy khoảng thời gian sản xuất thực tế từ nhật ký công đoạn."""

    result = query_df(
        """
        SELECT
            MIN(thoi_diem_bat_dau) AS a,
            MAX(thoi_diem_ket_thuc) AS b
        FROM nhat_ky_cong_doan
        WHERE thoi_diem_ket_thuc IS NOT NULL
        """
    )

    if result.empty or pd.isna(result.iloc[0]["a"]):
        return None, None

    return result.iloc[0]["a"], result.iloc[0]["b"]
