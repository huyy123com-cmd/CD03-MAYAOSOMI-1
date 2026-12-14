import random
import pandas as pd
import plotly.express as px
from datetime import timedelta

from db import database as db
from services import planning as P, execution as X, quality as Q, equipment as E, kpi as K
from services.common import to_dt, to_str
from simulator import station_sim as S


def chay_kich_ban(ten_kb, rule="EDD", break_prob=0.25, t2_defect=0.03, csv_dir=None, start_day="2026-11-10"):
    # Đặt lại xác suất lỗi T2 trong station_sim.py
    S.DEFECT_PROB["T2"] = t2_defect

    db.reset_db(csv_dir=csv_dir) if csv_dir else db.reset_db()

    T0 = f"{start_day} 06:00:00"
    for d in db.query_df("SELECT ma_dh FROM don_hang ORDER BY ma_dh").ma_dh:
        P.create_work_order(d, "2026-11-09 08:00:00")

    plan, _ = P.schedule_orders(rule, start_day)
    P.save_schedule(plan)

    for m in db.query_df("SELECT ma_lsx FROM lenh_san_xuat ORDER BY uu_tien").ma_lsx:
        P.auto_assign(m, "CA1", start_day)
        P.release_order(m, "2026-11-09 08:00:00")

    # 1. Chạy mô phỏng lấy danh sách sự kiện từ station_sim
    sim_results = S.simulate_released(T0, seed=1)

    # Lấy danh sách thiết bị và mã lỗi để ghi nhận thực tế vào SQLite
    tb_map = dict(db.query_df("SELECT ma_tram, ma_tb FROM thiet_bi").values)
    loi_df = db.query_df("SELECT ma_tram, ma_loi FROM ma_loi")
    loi_map = loi_df.groupby("ma_tram")["ma_loi"].apply(list).to_dict() if not loi_df.empty else {}

    rnd = random.Random(1)
    shift_min = 0  # Cộng dồn thời gian trễ nếu có dừng máy

    # 2. Ghi nhận thực tế vào SQLite theo trình tự các lệnh đã xếp lịch
    for m in db.query_df("SELECT ma_lsx FROM lenh_san_xuat ORDER BY uu_tien").ma_lsx:
        events = sim_results.get(m, [])
        for ev in events:
            tram = ev["ma_tram"]
            t_bd = to_dt(ev["bat_dau"]) + timedelta(minutes=shift_min)
            t_kt = to_dt(ev["ket_thuc"]) + timedelta(minutes=shift_min)

            # Mô phỏng dừng máy theo xác suất break_prob (Bảng 6.27: 10-40 phút, D-01..D-04)
            if rnd.random() < break_prob and tram in tb_map:
                dur_stop = rnd.randint(10, 40)
                t_stop_end = t_bd + timedelta(minutes=dur_stop)
                reason = rnd.choice(["D-01", "D-02", "D-03", "D-04"])
                E.record_downtime(tb_map[tram], to_str(t_bd), to_str(t_stop_end), reason, ma_lsx=m)
                t_kt += timedelta(minutes=dur_stop)
                shift_min += dur_stop

            # Ghi nhật ký bắt đầu & kết thúc công đoạn
            log_id = X.start_operation(m, tram, to_str(t_bd))
            X.finish_operation(log_id, ev["so_luong_dat"], ev["so_luong_loi"], to_str(t_kt))

            # Nếu có sản phẩm lỗi, ghi thêm phiếu kiểm tra QC để vẽ Pareto
            if ev["so_luong_loi"] > 0 and tram in loi_map:
                ma_loi = rnd.choice(loi_map[tram])
                Q.record_inspection(
                    m, tram, ev["so_luong_vao"], ev["so_luong_dat"],
                    ma_loi=ma_loi, so_luong_loi=ev["so_luong_loi"], ts=to_str(t_kt)
                )

    # 3. Tổng hợp các chỉ số KPI, OEE và Cảnh báo chất lượng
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
    # 1. Chạy 5 kịch bản chuẩn trên bộ dữ liệu mẫu cố định (đối chiếu Bảng 6.34)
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

    # 3. Chạy trên bộ dữ liệu biến thể ngành của nhóm (May áo sơ mi)
    ds_nganh = [
        chay_kich_ban("Ngành - Chuẩn (EDD)", rule="EDD", csv_dir="data/csv_ao_so_mi", start_day="2026-11-10"),
        chay_kich_ban("Ngành - Lỗi khâu may chính T2 8%", rule="EDD", t2_defect=0.08, csv_dir="data/csv_ao_so_mi", start_day="2026-11-10"),
    ]
    print("\n=== BẢNG KỊCH BẢN BIẾN THỂ NGÀNH (MAY ÁO SƠ MI) ===")
    print(pd.DataFrame(ds_nganh).to_string(index=False))
