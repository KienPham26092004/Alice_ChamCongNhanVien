import os
import time
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
from PIL import Image, ImageTk
import mysql.connector
import numpy as np
import sys
# -----------------------------------------------------------------------
# TỰ ĐỘNG TÌM ĐƯỜNG DẪN face_data/
# -----------------------------------------------------------------------
def tim_thu_muc_face_data():
    thu_muc_script = os.path.dirname(os.path.abspath(__file__))
    cac_vi_tri = [
        os.path.join(thu_muc_script, "face_data"),
        os.path.join(thu_muc_script, "..", "face_data"),
        os.path.join(thu_muc_script, "..", "..", "face_data"),
        os.path.join(os.getcwd(), "face_data"),
        r"D:\DoAnTotNghiep\face_data",
    ]
    for vi_tri in cac_vi_tri:
        duong_dan = os.path.normpath(vi_tri)
        if os.path.exists(duong_dan):
            print(f"[OK] Tim thay face_data tai: {duong_dan}")
            return duong_dan
    mac_dinh = os.path.normpath(os.path.join(thu_muc_script, "..", "face_data"))
    os.makedirs(mac_dinh, exist_ok=True)
    print(f"[INFO] Tao moi thu muc face_data tai: {mac_dinh}")
    return mac_dinh

FACE_DATA_DIR = tim_thu_muc_face_data()
print(f"[INFO] Su dung face_data: {FACE_DATA_DIR}")

# -----------------------------------------------------------------------
# CẤU HÌNH DATABASE
# -----------------------------------------------------------------------
DB_CONFIG = {
    "host": "localhost",
    "port": 3307,
    "user": "root",
    "password": "123456",
    "database": "QuanLyQuanCafe",
    "charset": "utf8mb4",
    "collation": "utf8mb4_unicode_ci"
}

DISTANCE_THRESHOLD = 0.45

# -----------------------------------------------------------------------
# DATABASE FUNCTIONS
# -----------------------------------------------------------------------
def get_connection():
    return mysql.connector.connect(**DB_CONFIG)

def get_all_nhan_vien():
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT ma_nhan_vien, ho_ten, chuc_vu FROM NHAN_VIEN WHERE trang_thai = 1")
        result = cursor.fetchall()
        cursor.close()
        conn.close()
        return result
    except Exception as e:
        print(f"[DB ERROR] {e}")
        return []

def dang_lam_viec(ma_nv):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM DIEM_DANH WHERE ma_nhan_vien = %s "
            "AND gio_ra IS NULL AND ngay_lam_viec = CURDATE()", (ma_nv,))
        count = cursor.fetchone()[0]
        cursor.close()
        conn.close()
        return count > 0
    except Exception as e:
        print(f"[DB ERROR] {e}")
        return False

def check_in(ma_nv, hinh_anh_path, ghi_chu=""):
    import random
    ma_diem_danh = "DD" + str(random.randint(10000000, 99999999))
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO DIEM_DANH(ma_diem_danh, ma_nhan_vien, hinh_anh_checkin, "
            "gio_vao, ngay_lam_viec, ghi_chu) VALUES(%s, %s, %s, NOW(), CURDATE(), %s)",
            (ma_diem_danh, ma_nv, hinh_anh_path, ghi_chu))
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Exception as e:
        print(f"[DB ERROR] check_in: {e}")
        return False

def check_out(ma_nv, hinh_anh_path, ghi_chu=""):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE DIEM_DANH SET gio_ra = NOW(), ghi_chu = %s, hinh_anh_checkout = %s "
            "WHERE ma_nhan_vien = %s AND gio_ra IS NULL AND ngay_lam_viec = CURDATE()",
            (ghi_chu, hinh_anh_path, ma_nv))
        affected = cursor.rowcount
        conn.commit()
        cursor.close()
        conn.close()
        return affected > 0
    except Exception as e:
        print(f"[DB ERROR] check_out: {e}")
        return False

def get_lich_su_hom_nay():
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT nv.ho_ten, dd.gio_vao, dd.gio_ra, dd.ghi_chu "
            "FROM DIEM_DANH dd "
            "JOIN NHAN_VIEN nv ON dd.ma_nhan_vien = nv.ma_nhan_vien "
            "WHERE dd.ngay_lam_viec = CURDATE() ORDER BY dd.gio_vao DESC")
        result = cursor.fetchall()
        cursor.close()
        conn.close()
        return result
    except Exception as e:
        print(f"[DB ERROR] {e}")
        return []

def lay_duong_dan_khuon_mat(ma_nv):
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT du_lieu_khuon_mat FROM NHAN_VIEN WHERE ma_nhan_vien = %s", (ma_nv,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()
        if row and row[0] and os.path.exists(row[0]):
            return row[0]
    except Exception as e:
        print(f"[DB ERROR] lay_duong_dan: {e}")
    local = os.path.join(FACE_DATA_DIR, ma_nv)
    return local if os.path.exists(local) else None

# -----------------------------------------------------------------------
# NHẬN DIỆN KHUÔN MẶT
# -----------------------------------------------------------------------
def tai_database_khuon_mat():
    try:
        from deepface import DeepFace
    except ImportError:
        print("[ERROR] Chua cai deepface!")
        return {}

    database = {}
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT ma_nhan_vien, du_lieu_khuon_mat FROM NHAN_VIEN "
            "WHERE trang_thai = 1 AND du_lieu_khuon_mat IS NOT NULL "
            "AND du_lieu_khuon_mat != ''")
        ds_db = cursor.fetchall()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"[DB ERROR] {e}")
        ds_db = []

    ma_nv_da_xu_ly = set()
    if ds_db:
        for nv in ds_db:
            ma_nv = nv["ma_nhan_vien"]
            nv_dir = nv["du_lieu_khuon_mat"]
            if not os.path.exists(nv_dir):
                nv_dir = os.path.join(FACE_DATA_DIR, ma_nv)
            if os.path.exists(nv_dir):
                _load_embeddings(database, ma_nv, nv_dir, DeepFace)
                ma_nv_da_xu_ly.add(ma_nv)

    if os.path.exists(FACE_DATA_DIR):
        for ma_nv in os.listdir(FACE_DATA_DIR):
            if ma_nv in ma_nv_da_xu_ly:
                continue
            nv_dir = os.path.join(FACE_DATA_DIR, ma_nv)
            if os.path.isdir(nv_dir):
                _load_embeddings(database, ma_nv, nv_dir, DeepFace)

    return database


def _load_embeddings(database, ma_nv, nv_dir, DeepFace):
    if not os.path.exists(nv_dir):
        return
    embeddings = []
    for img_file in os.listdir(nv_dir):
        if not img_file.lower().endswith(('.jpg', '.jpeg', '.png')):
            continue
        img_path = os.path.join(nv_dir, img_file)
        try:
            rep = DeepFace.represent(
                img_path=img_path,
                model_name="ArcFace",
                enforce_detection=False)
            if rep:
                embeddings.append(np.array(rep[0]["embedding"]))
        except Exception as e:
            print(f"[WARN] {img_path}: {e}")
    if embeddings:
        database[ma_nv] = embeddings
        print(f"[OK] Da tai {len(embeddings)} anh cho {ma_nv}")


def nhan_dien_khuon_mat(frame_rgb, database):
    try:
        from deepface import DeepFace
    except ImportError:
        return None, 1.0, "no_face"

    if not database:
        return None, 1.0, "no_data"

    try:
        faces = DeepFace.extract_faces(
            img_path=frame_rgb,
            enforce_detection=False,
            detector_backend="opencv")
        if not faces or faces[0]["confidence"] < 0.85:
            return None, 1.0, "no_face"

        rep = DeepFace.represent(
            img_path=frame_rgb,
            model_name="ArcFace",
            enforce_detection=False)
        if not rep:
            return None, 1.0, "no_face"

        query_embedding = np.array(rep[0]["embedding"])
        best_match = None
        best_distance = float('inf')

        for ma_nv, embeddings in database.items():
            for emb in embeddings:
                dot = np.dot(query_embedding, emb)
                norm = np.linalg.norm(query_embedding) * np.linalg.norm(emb)
                distance = 1 - dot / (norm + 1e-6)
                if distance < best_distance:
                    best_distance = distance
                    best_match = ma_nv

        if best_distance < DISTANCE_THRESHOLD:
            return best_match, best_distance, "found"
        else:
            return None, best_distance, "not_match"

    except Exception as e:
        print(f"[ERROR] Nhan dien: {e}")
        return None, 1.0, "error"

# -----------------------------------------------------------------------
# GIAO DIỆN
# -----------------------------------------------------------------------
# Kích thước cố định cho camera - KHÔNG thay đổi theo cửa sổ
CAM_W = 680
CAM_H = 500

class ChamCongApp:
    def __init__(self, root):
        self.root = root
        self.root.title("CHẤM CÔNG BẰNG KHUÔN MẶT - ALICE CAFE")
        self.root.geometry("1100x680")
        self.root.configure(bg="#1a252f")
        self.root.resizable(False, False)  # Khóa resize để tránh camera tràn

        self.cap = None
        self.is_running = False
        self.database_khuon_mat = {}
        self.ma_nv_nhan_ra = None
        self.ten_nv_nhan_ra = None
        self.ds_nhan_vien = {}
        self.lock_nhan_dien = False
        self._last_nhan_dien = 0

        self._build_ui()

        # Buộc vẽ xong UI trước khi làm gì khác
        self.root.update_idletasks()

        # Tải dữ liệu và camera SAU KHI UI đã sẵn sàng
        self.root.after(200, self._khoi_dong)

    def _khoi_dong(self):
        """Khởi động camera và tải dữ liệu sau khi UI đã sẵn sàng."""
        self._bat_camera()
        self._tai_du_lieu()
        self._refresh_lich_su()

    # -------------------------------------------------------------------
    def _build_ui(self):
        # HEADER
        header = tk.Frame(self.root, bg="#16a085", height=55)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="CHẤM CÔNG BẰNG KHUÔN MẶT - ALICE CAFE",
                 font=("Arial", 18, "bold"), bg="#16a085", fg="white").pack(expand=True)

        # MAIN
        main = tk.Frame(self.root, bg="#1a252f")
        main.pack(fill="both", expand=True, padx=12, pady=8)

        # ====== CỘT TRÁI: CAMERA ======
        left = tk.Frame(main, bg="#1a252f", width=CAM_W + 20)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)  # QUAN TRỌNG: khóa kích thước cột trái

        cam_frame = tk.LabelFrame(left, text="  Camera  ",
                                  font=("Arial", 11, "bold"),
                                  bg="#1a252f", fg="#1abc9c",
                                  bd=2, relief="groove",
                                  width=CAM_W + 10, height=CAM_H + 30)
        cam_frame.pack(padx=5, pady=(0, 5))
        cam_frame.pack_propagate(False)  # QUAN TRỌNG: khóa kích thước cam_frame

        # Label camera với kích thước CỐ ĐỊNH
        self.lbl_camera = tk.Label(cam_frame, bg="#111111",
                                   width=CAM_W, height=CAM_H)
        self.lbl_camera.place(x=5, y=5)  # Dùng place thay vì pack để tránh tràn

        # Trạng thái
        self.lbl_trang_thai = tk.Label(
            left, text="Đang khởi động...",
            font=("Arial", 12, "bold"),
            bg="#1a252f", fg="#f39c12",
            wraplength=CAM_W, width=CAM_W // 8)
        self.lbl_trang_thai.pack(pady=3)

        # Progress bar
        self.progress_var = tk.DoubleVar()
        self.progress = ttk.Progressbar(left, variable=self.progress_var,
                                        maximum=100, length=CAM_W)
        self.progress.pack(pady=2)

        # ====== CỘT PHẢI ======
        right = tk.Frame(main, bg="#1a252f")
        right.pack(side="right", fill="both", expand=True, padx=(10, 0))

        # Thẻ nhân viên
        card = tk.LabelFrame(right, text="  Nhân viên được nhận ra ",
                             font=("Arial", 10, "bold"),
                             bg="#2c3e50", fg="#ecf0f1", bd=2, relief="groove")
        card.pack(fill="x", pady=(0, 8))

        self.lbl_avt = tk.Label(card, bg="#2c3e50", width=10, height=5)
        self.lbl_avt.pack(pady=(8, 2))

        self.lbl_ten_nv = tk.Label(card, text="---",
                                   font=("Arial", 17, "bold"),
                                   bg="#2c3e50", fg="white")
        self.lbl_ten_nv.pack()

        self.lbl_ma_nv = tk.Label(card, text="",
                                  font=("Arial", 11),
                                  bg="#2c3e50", fg="#bdc3c7")
        self.lbl_ma_nv.pack(pady=(0, 3))

        self.lbl_trang_thai_lv = tk.Label(card, text="",
                                          font=("Arial", 11, "bold"),
                                          bg="#2c3e50", fg="#f39c12")
        self.lbl_trang_thai_lv.pack(pady=(0, 8))

        # Nút Check In / Check Out
        btn_frame = tk.Frame(right, bg="#1a252f")
        btn_frame.pack(fill="x", pady=4)

        self.btn_checkin = tk.Button(
            btn_frame, text="CHECK IN",
            font=("Arial", 13, "bold"),
            bg="#27ae60", fg="white", activebackground="#2ecc71",
            cursor="hand2", height=2,
            command=self._handle_checkin, state="disabled")
        self.btn_checkin.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.btn_checkout = tk.Button(
            btn_frame, text="CHECK OUT",
            font=("Arial", 13, "bold"),
            bg="#c0392b", fg="white", activebackground="#e74c3c",
            cursor="hand2", height=2,
            command=self._handle_checkout, state="disabled")
        self.btn_checkout.pack(side="right", fill="x", expand=True)

        # Nút nhận diện lại
        self.btn_nhan_dien = tk.Button(
            right, text="Nhận diện lại",
            font=("Arial", 11),
            bg="#8e44ad", fg="white",
            cursor="hand2",
            command=self._nhan_dien_thu_cong)
        self.btn_nhan_dien.pack(fill="x", pady=(4, 0))

        # Đồng hồ
        self.lbl_gio = tk.Label(right, text="",
                                font=("Arial", 26, "bold"),
                                bg="#1a252f", fg="#1abc9c")
        self.lbl_gio.pack(pady=6)
        self._cap_nhat_gio()

        # Lịch sử
        ls_frame = tk.LabelFrame(right, text="  Lịch sử chấm công hôm nay  ",
                                 font=("Arial", 10, "bold"),
                                 bg="#1a252f", fg="#ecf0f1", bd=2)
        ls_frame.pack(fill="both", expand=True)

        style = ttk.Style()
        style.configure("Custom.Treeview",
                        background="#2c3e50", foreground="white",
                        fieldbackground="#2c3e50", rowheight=24)
        style.configure("Custom.Treeview.Heading",
                        background="#ecf0f1", foreground="black",
                        font=("Arial", 9, "bold"))
        style.map("Custom.Treeview", background=[("selected", "#1abc9c")])

        cols = ("Họ tên", "Vào", "Ra", "Ghi chú")
        self.tree = ttk.Treeview(ls_frame, columns=cols,
                                 show="headings", height=10,
                                 style="Custom.Treeview")
        self.tree.heading("Họ tên", text="Họ tên")
        self.tree.heading("Vào", text="Vào")
        self.tree.heading("Ra", text="Ra")
        self.tree.heading("Ghi chú", text="Ghi chú")
        self.tree.column("Họ tên", width=110)
        self.tree.column("Vào", width=58, anchor="center")
        self.tree.column("Ra", width=58, anchor="center")
        self.tree.column("Ghi chú", width=72)

        scrollbar = ttk.Scrollbar(ls_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

    # -------------------------------------------------------------------
    def _tai_du_lieu(self):
        """Tải NV từ DB và embedding trong thread riêng."""
        ds = get_all_nhan_vien()
        self.ds_nhan_vien = {nv["ma_nhan_vien"]: nv["ho_ten"] for nv in ds}

        def tai_embedding():
            # Dùng biến cục bộ, truyền kết quả về main thread qua after()
            self.root.after(0, lambda: self._cap_nhat_trang_thai(
                "Dang tai mo hinh AI...", "#e67e22"))

            db = tai_database_khuon_mat()
            count = len(db)

            # Gán database và cập nhật UI trong main thread
            def cap_nhat_main():
                self.database_khuon_mat = db
                if count == 0:
                    self._cap_nhat_trang_thai(
                        "Sẵn sàng! Chưa có dữ liệu khuôn mặt", "#e67e22")
                else:
                    self._cap_nhat_trang_thai(
                        f"San sang! Da tai {count} nhan vien co du lieu khuon mat.", "#2ecc71")

            self.root.after(0, cap_nhat_main)

        threading.Thread(target=tai_embedding, daemon=True).start()

    # -------------------------------------------------------------------
    def _bat_camera(self):
        """Mở camera máy tính."""
        # Thử index 0 với DSHOW trước (camera máy tính thường ở đây)
        for index in range(3):
            for backend in [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]:
                try:
                    cap = cv2.VideoCapture(index, backend)
                    if not cap.isOpened():
                        cap.release()
                        continue
                    # Warm up: đọc vài frame bỏ đi
                    for _ in range(5):
                        cap.read()
                        time.sleep(0.05)
                    ret, frame = cap.read()
                    if (ret and frame is not None and
                            frame.ndim == 3 and
                            frame.shape[0] > 0 and frame.shape[1] > 0):
                        self.cap = cap
                        print(f"[OK] Camera may tinh: index={index}, backend={backend}")
                        self.is_running = True
                        self.root.after(300, self._loop_camera)
                        return
                    cap.release()
                except Exception as e:
                    print(f"[WARN] Camera {index}/{backend}: {e}")
                    continue

        self._cap_nhat_trang_thai("Khong tim thay camera may tinh!", "#e74c3c")

    def _loop_camera(self):
        if not self.is_running or self.cap is None:
            return
        try:
            ret, frame = self.cap.read()
            if (ret and frame is not None and
                    frame.ndim == 3 and
                    frame.shape[0] > 0 and frame.shape[1] > 0):
                frame = cv2.flip(frame, 1)
                self._hien_thi_camera(frame)
                now = time.time()
                if now - self._last_nhan_dien > 1.5 and not self.lock_nhan_dien:
                    self._last_nhan_dien = now
                    self._nhan_dien_async(frame.copy())
        except cv2.error:
            pass
        except Exception as e:
            print(f"[WARN] Loop: {e}")
        self.root.after(30, self._loop_camera)

    def _hien_thi_camera(self, frame):
        """Hiển thị frame với kích thước CỐ ĐỊNH CAM_W x CAM_H."""
        try:
            if self.ma_nv_nhan_ra:
                cv2.putText(frame, self.ten_nv_nhan_ra,
                            (10, 35), cv2.FONT_HERSHEY_SIMPLEX,
                            1.0, (0, 255, 100), 2)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            # Resize về đúng kích thước cố định
            img = Image.fromarray(rgb).resize((CAM_W, CAM_H), Image.LANCZOS)
            imgtk = ImageTk.PhotoImage(img)
            self.lbl_camera.imgtk = imgtk
            self.lbl_camera.configure(image=imgtk)
        except Exception as e:
            print(f"[WARN] Hien thi: {e}")

    def _nhan_dien_async(self, frame):
        if self.lock_nhan_dien:
            return
        self.lock_nhan_dien = True

        def run():
            try:
                # Nhận diện 3 lần liên tiếp, lấy kết quả xuất hiện nhiều nhất
                ket_qua = []
                for _ in range(3):
                    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    ma_nv, distance, trang_thai = nhan_dien_khuon_mat(
                        frame_rgb, self.database_khuon_mat)
                    if trang_thai == "found":
                        ket_qua.append((ma_nv, distance))

                if not ket_qua:
                    self.root.after(0, self._reset_card)
                    self.root.after(0, lambda: self.progress_var.set(0))
                    return

                # Lấy kết quả có distance nhỏ nhất (chính xác nhất)
                best = min(ket_qua, key=lambda x: x[1])
                ma_nv, distance = best

                if ma_nv in self.ds_nhan_vien:
                    ho_ten = self.ds_nhan_vien[ma_nv]
                    confidence = max(0, int((1 - distance / DISTANCE_THRESHOLD) * 100))
                    self.root.after(0, lambda: self.progress_var.set(confidence))
                    self.root.after(0, lambda: self._cap_nhat_card(ma_nv, ho_ten, distance))
                else:
                    self.root.after(0, self._reset_card)

            finally:
                self.lock_nhan_dien = False

        threading.Thread(target=run, daemon=True).start()

    def _nhan_dien_thu_cong(self):
        if self.cap is None:
            return
        ret, frame = self.cap.read()
        if ret and frame is not None:
            frame = cv2.flip(frame, 1)
            self._nhan_dien_async(frame.copy())

    # -------------------------------------------------------------------
    def _cap_nhat_card(self, ma_nv, ho_ten, distance):
        self.ma_nv_nhan_ra = ma_nv
        self.ten_nv_nhan_ra = ho_ten
        self.lbl_ten_nv.config(text=ho_ten, fg="#2ecc71")
        self.lbl_ma_nv.config(
            text=f"Ma: {ma_nv}  |  Do chinh xac: {int((1 - distance) * 100)}%")
        self._hien_anh_dai_dien(ma_nv)
        dang_lv = dang_lam_viec(ma_nv)
        if dang_lv:
            self.lbl_trang_thai_lv.config(text="Trạng thái: Đang trong ca", fg="#e74c3c")
            self.btn_checkin.config(state="disabled")
            self.btn_checkout.config(state="normal")
        else:
            self.lbl_trang_thai_lv.config(text="trạng thái: Chưa vào ca", fg="#27ae60")
            self.btn_checkin.config(state="normal")
            self.btn_checkout.config(state="disabled")
        self._cap_nhat_trang_thai(f"Đã nhận ra: {ho_ten} ({ma_nv})", "#2ecc71")

    def _reset_card(self):
        self.ma_nv_nhan_ra = None
        self.ten_nv_nhan_ra = None
        self.lbl_ten_nv.config(text="---", fg="white")
        self.lbl_ma_nv.config(text="")
        self.lbl_trang_thai_lv.config(text="")
        self.lbl_avt.config(image="", text="")
        self.btn_checkin.config(state="disabled")
        self.btn_checkout.config(state="disabled")
        self._cap_nhat_trang_thai("Đang chờ nhận diện...", "#f39c12")

    def _hien_anh_dai_dien(self, ma_nv):
        nv_dir = lay_duong_dan_khuon_mat(ma_nv)
        if not nv_dir or not os.path.exists(nv_dir):
            self.lbl_avt.config(image="", text="No img")
            return
        files = [f for f in os.listdir(nv_dir)
                 if f.lower().endswith(('.jpg', '.jpeg', '.png'))]
        if not files:
            return
        files.sort(key=lambda f: os.path.getmtime(os.path.join(nv_dir, f)), reverse=True)
        try:
            img = Image.open(os.path.join(nv_dir, files[0])).resize((90, 90))
            imgtk = ImageTk.PhotoImage(img)
            self.lbl_avt.imgtk = imgtk
            self.lbl_avt.config(image=imgtk, text="")
        except:
            pass

    # -------------------------------------------------------------------
    def _handle_checkin(self):
        if not self.ma_nv_nhan_ra:
            messagebox.showwarning("Cảnh báo", "Chưa nhận ra nhân viên!")
            return
        if dang_lam_viec(self.ma_nv_nhan_ra):
            messagebox.showinfo("Thông báo", f"{self.ten_nv_nhan_ra} đã check-in rồi!")
            return
        anh_path = self._chup_luu_anh("checkin")
        now = datetime.now()
        ghi_chu = "Đi muộn" if now > now.replace(hour=8, minute=0, second=0) else "Đúng giờ"
        ma_nv_temp = self.ma_nv_nhan_ra
        ten_nv_temp = self.ten_nv_nhan_ra
        if check_in(ma_nv_temp, anh_path, ghi_chu):
            messagebox.showinfo("Thành công",
                f"CHECK IN thành công!\n{ten_nv_temp}\n"
                f"Lúc: {now.strftime('%H:%M:%S')}\nGhi chú: {ghi_chu}")
            self._refresh_lich_su()
            if ma_nv_temp:
                self._cap_nhat_card(ma_nv_temp, ten_nv_temp, 0.1)
        else:
            messagebox.showerror("Loi", "Khong the luu Check-in vao CSDL!")

    def _handle_checkout(self):
        if not self.ma_nv_nhan_ra:
            messagebox.showwarning("Cảnh báo", "Chưa nhận ra nhân viên!")
            return
        if not dang_lam_viec(self.ma_nv_nhan_ra):
            messagebox.showinfo("Thông báo", f"{self.ten_nv_nhan_ra} chưa check check-in!")
            return
        anh_path = self._chup_luu_anh("checkout")
        now = datetime.now()
        ma_nv_temp = self.ma_nv_nhan_ra
        ten_nv_temp = self.ten_nv_nhan_ra
        if check_out(ma_nv_temp, anh_path, ""):
            messagebox.showinfo("Thành công",
                f"CHECK OUT thành công!\n{ten_nv_temp}\n"
                f"Lúc: {now.strftime('%H:%M:%S')}")
            self._refresh_lich_su()
            if ma_nv_temp:
                self._cap_nhat_card(ma_nv_temp, ten_nv_temp, 0.1)
        else:
            messagebox.showerror("Loi", "Khong the luu check-out vao CSDL!")

    def _chup_luu_anh(self, loai):
        if self.cap is None:
            return ""
        ret, frame = self.cap.read()
        if not ret:
            return ""
        try:
            thu_muc_script = os.path.dirname(os.path.abspath(__file__))
            photos_dir = os.path.join(thu_muc_script, "photos")
            os.makedirs(photos_dir, exist_ok=True)
            filename = f"{loai}_{self.ma_nv_nhan_ra}_{int(time.time())}.jpg"
            path = os.path.join(photos_dir, filename)
            cv2.imwrite(path, cv2.flip(frame, 1))
            return os.path.abspath(path)
        except:
            return ""

    # -------------------------------------------------------------------
    def _refresh_lich_su(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        for rec in get_lich_su_hom_nay():
            gio_vao = str(rec["gio_vao"])[11:19] if rec["gio_vao"] else ""
            gio_ra = str(rec["gio_ra"])[11:19] if rec["gio_ra"] else "Đang làm..."
            self.tree.insert("", "end", values=(
                rec["ho_ten"], gio_vao, gio_ra, rec["ghi_chu"] or ""))
        self.root.after(30000, self._refresh_lich_su)

    def _cap_nhat_trang_thai(self, msg, color="#ecf0f1"):
        try:
            self.lbl_trang_thai.config(text=msg, fg=color)
        except:
            pass

    def _cap_nhat_gio(self):
        self.lbl_gio.config(text=datetime.now().strftime("%H:%M:%S"))
        self.root.after(1000, self._cap_nhat_gio)

    def on_close(self):
        self.is_running = False
        if self.cap:
            self.cap.release()
        self.root.destroy()


# -----------------------------------------------------------------------
# ENTRY POINT
# -----------------------------------------------------------------------
if __name__ == "__main__":
    missing = []
    try:
        import cv2
    except ImportError:
        missing.append("opencv-python")
    try:
        import mysql.connector
    except ImportError:
        missing.append("mysql-connector-python")
    try:
        from deepface import DeepFace
    except ImportError:
        missing.append("deepface")

    if missing:
        print("=" * 60)
        print("THIEU THU VIEN! Hay chay lenh sau de cai dat:")
        print(f"  pip install {' '.join(missing)}")
        if "deepface" in missing:
            print("  pip install tf-keras tensorflow")
        print("=" * 60)
        # input("Nhan Enter de thoat...")
        sys.exit(1)

    root = tk.Tk()
    app = ChamCongApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()