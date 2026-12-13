
"""M7 Báo cáo KPI và xuất báo cáo về ERP."""

import pandas as pd

from db.database import query_df
from services.common import minutes_between, to_dt


def order_results():
    """Danh sách lệnh đã hoàn thành, lead time và tình trạng giao đúng hạn."""

    df = query_df(
        """
        SELECT
            l.ma_lsx,
            l.ma_dh,
            l.ma_san_pham,
            l.so_luong_ke_hoach,
            l.so_luong_dat,
            l.so_luong_loi,
            l.trang_thai,
            d.ngay_giao,
            MIN(n.thoi_diem_bat_dau) AS bat_dau,
            MAX(n.thoi_diem_ket_thuc) AS ket_thuc
        FROM lenh_san_xuat l
        JOIN don_hang d ON d.ma_dh = l.ma_dh
        JOIN nhat_ky_cong_doan n ON n.ma_lsx = l.ma_lsx
        WHERE
            LOWER(l.trang_thai) LIKE '%hoàn thành%'
            OR LOWER(l.trang_thai) LIKE '%đã đóng%'
        GROUP BY
            l.ma_lsx, l.ma_dh, l.ma_san_pham,
            l.so_luong_ke_hoach, l.so_luong_dat,
            l.so_luong_loi, l.trang_thai, d.ngay_giao
        HAVING
            MIN(n.thoi_diem_bat_dau) IS NOT NULL
            AND MAX(n.thoi_diem_ket_thuc) IS NOT NULL
        ORDER BY l.ma_lsx
        """
    )

    columns = [
        "ma_lsx", "ma_dh", "ma_san_pham",
        "so_luong_ke_hoach", "so_luong_dat", "so_luong_loi",
        "trang_thai", "ngay_giao", "bat_dau", "ket_thuc",
        "lead_time_phut", "dung_han"
    ]

    if df.empty:
        return pd.DataFrame(columns=columns)

    lead_times = []
    on_time = []

    for _, row in df.iterrows():
        lead_times.append(
            round(
                minutes_between(row["bat_dau"], row["ket_thuc"]),
                1
            )
        )

        deadline = to_dt(str(row["ngay_giao"])[:10] + " 22:00:00")
        finish = to_dt(row["ket_thuc"])
        on_time.append(finish <= deadline)

    df["lead_time_phut"] = lead_times
    df["dung_han"] = on_time

    return df[columns]


def kpi_summary():
    """Các chỉ số tổng hợp cho Dashboard."""

    # Số lệnh theo trạng thái.
    status_df = query_df(
        """
        SELECT trang_thai, COUNT(*) AS so_lenh
        FROM lenh_san_xuat
        GROUP BY trang_thai
        ORDER BY trang_thai
        """
    )

    if status_df.empty:
        status_data = {}
    else:
        status_data = dict(
            zip(status_df["trang_thai"], status_df["so_lenh"])
        )

    # Tổng sản phẩm đạt tại trạm cuối cùng.
    final_output = query_df(
        """
        SELECT COALESCE(SUM(n.so_luong_dat), 0) AS tong_dat
        FROM nhat_ky_cong_doan n
        JOIN tram t ON t.ma_tram = n.ma_tram
        WHERE t.thu_tu_tren_day_chuyen = (
            SELECT MAX(thu_tu_tren_day_chuyen)
            FROM tram
        )
        AND n.thoi_diem_ket_thuc IS NOT NULL
        """
    )

    finished_quantity = (
        int(final_output.iloc[0]["tong_dat"])
        if not final_output.empty else 0
    )

    # Tỷ lệ lỗi trên toàn bộ sản lượng đã thực hiện.
    quality = query_df(
        """
        SELECT
            COALESCE(SUM(so_luong_dat), 0) AS so_dat,
            COALESCE(SUM(so_luong_loi), 0) AS so_loi
        FROM nhat_ky_cong_doan
        WHERE thoi_diem_ket_thuc IS NOT NULL
        """
    )

    good = float(quality.iloc[0]["so_dat"]) if not quality.empty else 0
    defect = float(quality.iloc[0]["so_loi"]) if not quality.empty else 0
    total = good + defect

    defect_rate = defect / total if total > 0 else 0.0

    # Tỷ lệ giao đúng hạn và lead time trung bình.
    results = order_results()

    if results.empty:
        on_time_rate = None
        average_lead_time = None
    else:
        on_time_rate = float(results["dung_han"].mean())
        average_lead_time = float(
            results["lead_time_phut"].mean()
        )

    return {
        "lenh_theo_trang_thai": status_data,
        "thanh_pham_dat": finished_quantity,
        "ty_le_loi": round(defect_rate, 4),
        "ty_le_dung_han": (
            round(on_time_rate, 4)
            if on_time_rate is not None else None
        ),
        "lead_time_tb_phut": (
            round(average_lead_time, 1)
            if average_lead_time is not None else None
        )
    }


def export_erp_report(path):
    """Xuất kết quả sản xuất và tiêu hao vật tư ra CSV UTF-8."""

    results = order_results()

    # Tổng lượng vật tư xuất dùng theo lệnh và mã vật tư.
    materials = query_df(
        """
        SELECT
            g.ma_lsx,
            l.ma_vat_tu,
            v.ten_vat_tu,
            SUM(g.so_luong) AS so_luong_tieu_hao
        FROM giao_dich_kho g
        JOIN lo_vat_tu l ON l.ma_lo = g.ma_lo
        JOIN vat_tu v ON v.ma_vat_tu = l.ma_vat_tu
        WHERE g.loai = 'xuất'
          AND g.ma_lsx IS NOT NULL
        GROUP BY g.ma_lsx, l.ma_vat_tu, v.ten_vat_tu
        ORDER BY g.ma_lsx, l.ma_vat_tu
        """
    )

    if not materials.empty:
        materials["cot_vat_tu"] = (
            materials["ma_vat_tu"] + " - " + materials["ten_vat_tu"]
        )

        pivot = materials.pivot_table(
            index="ma_lsx",
            columns="cot_vat_tu",
            values="so_luong_tieu_hao",
            aggfunc="sum",
            fill_value=0
        ).reset_index()

        results = results.merge(
            pivot,
            on="ma_lsx",
            how="left"
        )

    results.to_csv(path, index=False, encoding="utf-8-sig")

    return path
