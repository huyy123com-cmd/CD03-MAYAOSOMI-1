from datetime import datetime
import pandas as pd
from db.database import execute, fetch_one, query_df


def record_inspection(
    ma_lsx: str,
    ma_tram: str,
    so_mau: int,
    so_dat: int,
    ma_loi: str | None = None,
    so_luong_loi: int = 0,
    ma_nv_qc: str | None = None,
    thoi_diem: str | None = None,
) -> int:
    """Ghi nhận phiếu kiểm tra chất lượng (QC)."""
    if so_mau <= 0:
        raise ValueError("Số mẫu kiểm tra phải lớn hơn 0.")
    if so_dat < 0 or so_luong_loi < 0:
        raise ValueError("Số lượng đạt và số lượng lỗi không được âm.")
    if so_dat + so_luong_loi != so_mau:
        raise ValueError("Tổng số lượng đạt và lỗi phải bằng số mẫu kiểm tra.")
    if so_luong_loi > 0 and not ma_loi:
        raise ValueError("Phải chọn mã lỗi khi có sản phẩm lỗi.")

    order = fetch_one("SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if not order:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}.")

    station = fetch_one("SELECT ma_tram FROM tram WHERE ma_tram = ?", (ma_tram,))
    if not station:
        raise ValueError(f"Không tìm thấy trạm {ma_tram}.")

    ts = thoi_diem or datetime.now().replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")
    ket_luan = "Đạt" if so_luong_loi == 0 else "Không đạt"

    return execute(
        """
        INSERT INTO kiem_tra_chat_luong
            (ma_lsx, ma_tram, thoi_diem, so_mau, so_dat, ma_loi, so_luong_loi, ket_luan, ma_nv_qc)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (ma_lsx, ma_tram, ts, int(so_mau), int(so_dat), ma_loi, int(so_luong_loi), ket_luan, ma_nv_qc),
    )


def pareto_defects() -> pd.DataFrame:
    """Tổng hợp số lượng lỗi theo mã lỗi và tính tỷ lệ tích lũy cho biểu đồ Pareto."""
    df = query_df(
        """
        SELECT q.ma_loi,
               COALESCE(m.ten_loi, q.ma_loi) AS ten_loi,
               SUM(q.so_luong_loi) AS so_luong
        FROM kiem_tra_chat_luong q
        LEFT JOIN ma_loi m ON m.ma_loi = q.ma_loi
        WHERE q.ma_loi IS NOT NULL AND q.so_luong_loi > 0
        GROUP BY q.ma_loi, m.ten_loi
        ORDER BY so_luong DESC, q.ma_loi ASC
        """
    )
    if df.empty:
        return pd.DataFrame(columns=["ma_loi", "ten_loi", "so_luong", "ty_le", "ty_le_tich_luy"])

    tong_loi = df["so_luong"].sum()
    df["ty_le"] = df["so_luong"] / tong_loi
    df["ty_le_tich_luy"] = df["ty_le"].cumsum()
    return df


def defect_rate_by_station() -> pd.DataFrame:
    """Tính tỷ lệ lỗi theo từng trạm dựa trên nhật ký công đoạn đã hoàn thành."""
    df = query_df(
        """
        SELECT ma_tram,
               SUM(COALESCE(so_luong_dat, 0)) AS dat,
               SUM(COALESCE(so_luong_loi, 0)) AS loi
        FROM nhat_ky_cong_doan
        WHERE thoi_diem_ket_thuc IS NOT NULL
        GROUP BY ma_tram
        ORDER BY ma_tram
        """
    )
    if df.empty:
        return pd.DataFrame(columns=["ma_tram", "dat", "loi", "ty_le_loi"])

    tong = df["dat"] + df["loi"]
    df["ty_le_loi"] = df.apply(lambda r: (r["loi"] / (r["dat"] + r["loi"])) if (r["dat"] + r["loi"]) > 0 else 0.0, axis=1)
    return df


def quality_alerts(threshold: float = 0.05) -> pd.DataFrame:
    """Lọc các trạm có tỷ lệ lỗi vượt ngưỡng cảnh báo."""
    df = defect_rate_by_station()
    if df.empty:
        return df
    return df[df["ty_le_loi"] > threshold].reset_index(drop=True)
