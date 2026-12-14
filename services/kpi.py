import pandas as pd
from db.database import query_df


def order_results():
    """Mỗi lệnh đã xong: thời điểm bắt đầu T1, kết thúc T5, lead time, đúng hạn hay không."""
    df = query_df("""SELECT l.ma_lsx, l.ma_dh, d.ma_kh, l.ma_san_pham, l.so_luong_ke_hoach, l.so_luong_dat,
                     l.so_luong_loi, d.ngay_giao,
                     (SELECT MIN(thoi_diem_bat_dau) FROM nhat_ky_cong_doan n WHERE n.ma_lsx = l.ma_lsx) AS bat_dau,
                     (SELECT MAX(thoi_diem_ket_thuc) FROM nhat_ky_cong_doan n WHERE n.ma_lsx = l.ma_lsx) AS ket_thuc
                     FROM lenh_san_xuat l JOIN don_hang d ON d.ma_dh = l.ma_dh
                     WHERE l.trang_thai IN ('Hoàn thành', 'Đã đóng', 'HOAN_THANH', 'DA_DONG')""")
    if df.empty:
        return df

    t_bd = pd.to_datetime(df["bat_dau"])
    t_kt = pd.to_datetime(df["ket_thuc"])
    t_giao = pd.to_datetime(df["ngay_giao"]).dt.normalize() + pd.Timedelta(hours=22)

    df["lead_time_phut"] = ((t_kt - t_bd).dt.total_seconds() / 60.0).round(1)
    df["dung_han"] = t_kt <= t_giao
    return df


def kpi_summary():
    """Tổng hợp 4 chỉ số KPI chính và số lệnh theo trạng thái."""
    df_lsx = query_df("SELECT trang_thai, so_luong_dat, so_luong_loi FROM lenh_san_xuat")

    thanh_pham_dat = int(df_lsx["so_luong_dat"].sum()) if not df_lsx.empty else 0
    tong_loi = int(df_lsx["so_luong_loi"].sum()) if not df_lsx.empty else 0
    tong_sp = thanh_pham_dat + tong_loi
    ty_le_loi = (tong_loi / tong_sp) if tong_sp > 0 else 0.0

    lenh_theo_trang_thai = df_lsx["trang_thai"].value_counts().to_dict() if not df_lsx.empty else {}

    res = order_results()
    if res.empty:
        ty_le_dung_han = None
        lead_time_tb_phut = None
    else:
        ty_le_dung_han = float(res["dung_han"].mean())
        lead_time_tb_phut = float(res["lead_time_phut"].mean())

    return {
        "thanh_pham_dat": thanh_pham_dat,
        "ty_le_loi": ty_le_loi,
        "ty_le_dung_han": ty_le_dung_han,
        "lead_time_tb_phut": lead_time_tb_phut,
        "lenh_theo_trang_thai": lenh_theo_trang_thai,
    }


def export_erp_report(path):
    """Xuất bảng kết quả từng lệnh sản xuất ra file CSV."""
    df = order_results()
    df.to_csv(path, index=False, encoding="utf-8-sig")
