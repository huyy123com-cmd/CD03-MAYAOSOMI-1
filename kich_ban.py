import random
import pandas as pd
import plotly.express as px
from datetime import timedelta

from db import database as db
from services import planning as P, execution as X, quality as Q, equipment as E, kpi as K
from services.common import to_dt, to_str


def chay_kich_ban(ten_kb, rule="EDD", break_prob=0.25, t2_defect=0.03, csv_dir=None, start_day="2026-11-10"):
    db.reset_db(csv_dir=csv_dir) if csv_dir else db.reset_db()

    for d in db.query_df("SELECT ma_dh FROM don_hang ORDER BY ma_dh").ma_dh:
        P.create_work_order(d, "2026-11-09 08:00:00")

    plan, _ = P.schedule_orders(rule, start_day)
    P.save_schedule(plan)

    for m in db.query_df("SELECT ma_lsx FROM lenh_san_xuat ORDER BY uu_tien").ma_lsx:
        P.auto_assign(m, "CA1", start_day)
        P.release_order(m, "2026-11-09 08:00:00")

    routes = db.query_df("SELECT * FROM quy_trinh ORDER BY ma_san_pham, thu_tu")
    stations = list(db.query_df("SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")["ma_tram"])
    tb_map = dict(db.query_df("SELECT ma_tram, ma_tb FROM thiet_bi").values)
    loi_df = db.query_df("SELECT ma_loi FROM ma_loi")
    loi_map = loi_df["ma_loi"].tolist() if not loi_df.empty else []

    defect_probs = {"T1": 0.01, "T2": t2_defect, "T3": 0.02, "T4": 0.02, "T5": 0.01}
    free_at = {s: to_dt(f"{start_day} 06:00:00") for s in stations}

    orders = db.query_df("SELECT ma_lsx, ma_san_pham, so_luong_ke_hoach FROM lenh_san_xuat ORDER BY uu_tien, ma_lsx")

    for idx, o in enumerate(orders.itertuples()):
        rnd = random.Random(1 + idx)
        qty = int(o.so_luong_ke_hoach)
        cur_t = to_dt(f"{start_day} 06:00:00")
        rt = routes[routes["ma_san_pham"] == o.ma_san_pham].set_index("ma_tram")

        for s in stations:
            t_bd = max(cur_t, free_at[s])
            setup = float(rt.loc[s, "thoi_gian_chuan_bi_phut"] or 0)
            std = float(rt.loc[s, "thoi_gian_chuan_phut"])
            dur = setup + qty * std * rnd.uniform(1.0, 1.12)

            if rnd.random() < break_prob and s in tb_map:
                dur_stop = rnd.randint(10, 40)
                t_stop_end = (t_bd + timedelta(minutes=dur_stop)).replace(microsecond=0)
                reason = rnd.choice(["D-01", "D-02", "D-03", "D-04"])
                E.record_downtime(tb_map[s], to_str(t_bd), to_str(t_stop_end), reason, ma_lsx=o.ma_lsx)
                dur += dur_stop

            t_kt = (t_bd + timedelta(minutes=dur)).replace(microsecond=0)
            free_at[s] = t_kt
            cur_t = t_kt

            p_err = defect_probs.get(s, 0.01)
            loi = sum(rnd.random() < p_err for _ in range(qty))
            dat = qty - loi

            log_id = X.start_operation(o.ma_lsx, s, to_str(t_bd))
            X.finish_operation(log_id, dat, loi, to_str(t_kt))

            if loi > 0 and loi_map:
                ma_loi = rnd.choice(loi_map)
                Q.record_inspection(o.ma_lsx, s, qty, dat, ma_loi=ma_loi, so_luong_loi=loi)

            qty = dat

    kpi = K.kpi_summary()
    tu, den = E.production_window()
    oee_df = E.oee_all(tu, den).set_index("ma_tram")
    dm_df = E.downtime_summary()
    alerts = Q.quality_alerts(0.05)

    cb = "không"
    if not alerts.empty:
        r = alerts.iloc[0]
        cb = f"{r['ma_tram']}: {int(r['loi'])}/{int(r['dat'] + r['loi'])} = {r['ty_le_loi']:.1%}"

    return {
        "Kịch bản": ten_kb,
        "Kết thúc công đoạn cuối": den,
        "Thành phẩm đạt": kpi["thanh_pham_dat"],
        "Tỷ lệ lỗi": f"{kpi['ty_le_loi']:.2%}",
        "Giao đúng hạn": f"{kpi['ty_le_dung_han']:.1%}" if kpi["ty_le_dung_han"] is not None else "N/A",
        "Lead time TB (phút)": kpi["lead_time_tb_phut"],
        "Lead time TB (giờ)": round((kpi["lead_time_tb_phut"] or 0) / 60, 1),
        "Tổng dừng máy (phút)": int(dm_df["phut"].sum()) if not dm_df.empty else 0,
        "OEE T2": oee_df.loc["T2", "OEE"],
        "Cảnh báo chất lượng (> 5%)": cb,
    }


if __name__ == "__main__":
    # 1. Chạy 5 kịch bản chuẩn trên bộ dữ liệu mẫu cố định (Bảng 6.34)
    mau = "tests/csv_mau"
    ds_chuan = [
        chay_kich_ban("KB0 (EDD)", rule="EDD", csv_dir=mau),
        chay_kich_ban("KB1 (FIFO)", rule="FIFO", csv_dir=mau),
        chay_kich_ban("KB2 (SPT)", rule="SPT", csv_dir=mau),
        chay_kich_ban("KB3 (hỏng 75%)", break_prob=0.75, csv_dir=mau),
        chay_kich_ban("KB4 (lỗi T2 8%)", t2_defect=0.08, csv_dir=mau),
    ]
    df_chuan = pd.DataFrame(ds_chuan)
    print("\n=== BẢNG 6.34: KẾT QUẢ SO SÁNH 5 KỊCH BẢN CHUẨN ===")
    print(df_chuan.to_string(index=False))

    # 2. Vẽ Hình 6.29 bằng Plotly
    px.bar(df_chuan, x="Kịch bản", y="Lead time TB (giờ)", text="Lead time TB (giờ)",
           title="Lead time trung bình (giờ)").show()
    px.bar(df_chuan, x="Kịch bản", y="Tổng dừng máy (phút)", text="Tổng dừng máy (phút)",
           title="Tổng thời gian dừng máy (phút)").show()

    # 3. Chạy trên bộ dữ liệu biến thể ngành của nhóm (CD03 - May áo sơ mi)
    ds_nganh = [
        chay_kich_ban("Ngành - Chuẩn (EDD)", rule="EDD", csv_dir="data/csv_ao_so_mi", start_day="2026-11-10"),
        chay_kich_ban("Ngành - Lỗi khâu may chính T2 8%", rule="EDD", t2_defect=0.08, csv_dir="data/csv_ao_so_mi", start_day="2026-11-10"),
    ]
    print("\n=== BẢNG KỊCH BẢN BIẾN THỂ NGÀNH (MAY ÁO SƠ MI) ===")
    print(pd.DataFrame(ds_nganh).to_string(index=False))
