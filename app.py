import os
import json
import uuid
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
BLOCKS_DIR = os.path.join(DATA_DIR, "blocks")
FAT_PATH = os.path.join(DATA_DIR, "fat.json")
USERS_PATH = os.path.join(APP_DIR, "users.json")

CHUNK_SIZE = 20

app = Flask(__name__)
app.secret_key = "clave"


def ensure_dirs():
    os.makedirs(BLOCKS_DIR, exist_ok=True)
    if not os.path.exists(FAT_PATH):
        with open(FAT_PATH, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2)
    if not os.path.exists(USERS_PATH):
        admin = {"admin": {"password": "adminpass", "is_admin": True}}
        with open(USERS_PATH, "w", encoding="utf-8") as f:
            json.dump(admin, f, indent=2)

def read_fat():
    with open(FAT_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def write_fat(data):
    with open(FAT_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def read_users():
    with open(USERS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def write_users(data):
    with open(USERS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def now_iso():
    return datetime.utcnow().isoformat()

def find_fat_entry(fname):
    fat = read_fat()
    for e in fat:
        if e["name"] == fname:
            return e
    return None


def create_blocks_from_text(text):
    chunks = [text[i:i+CHUNK_SIZE] for i in range(0, len(text), CHUNK_SIZE)] or [""]
    prev_path = None
    first_path = None
    for i, chunk in enumerate(chunks):
        block_id = str(uuid.uuid4())
        filename = f"{block_id}.json"
        path = os.path.join(BLOCKS_DIR, filename)
        eof = (i == len(chunks) - 1)
        next_rel = None
        if not eof:
            next_rel = os.path.join("blocks", f"{str(uuid.uuid4())}.json")  # placeholder
    ids = [str(uuid.uuid4()) for _ in chunks]
    paths = [os.path.join("blocks", f"{i}.json") for i in ids]
    for idx, (block_id, chunk) in enumerate(zip(ids, chunks)):
        filename = f"{block_id}.json"
        path_abs = os.path.join(BLOCKS_DIR, filename)
        next_rel = None
        eof = (idx == len(chunks) - 1)
        if not eof:
            next_rel = os.path.join("blocks", f"{ids[idx+1]}.json")
        block = {
            "data": chunk,
            "next": next_rel,
            "eof": eof
        }
        with open(path_abs, "w", encoding="utf-8") as f:
            json.dump(block, f, indent=2, ensure_ascii=False)
    first_rel = paths[0] if paths else None
    total_chars = len(text)
    return first_rel, total_chars

def read_all_blocks(start_relpath):
    if not start_relpath:
        return ""
    parts = start_relpath.split(os.sep)
    current = os.path.join(DATA_DIR, start_relpath)
    out = []
    visited = set()
    while current and os.path.exists(current):
        if current in visited:
            break
        visited.add(current)
        with open(current, "r", encoding="utf-8") as f:
            block = json.load(f)
        out.append(block.get("data", ""))
        if block.get("eof", False):
            break
        nxt = block.get("next")
        if not nxt:
            break
        current = os.path.join(DATA_DIR, nxt)
    return "".join(out)

def delete_blocks(start_relpath):
    if not start_relpath:
        return
    current = os.path.join(DATA_DIR, start_relpath)
    visited = set()
    while current and os.path.exists(current):
        if current in visited:
            break
        visited.add(current)
        try:
            with open(current, "r", encoding="utf-8") as f:
                block = json.load(f)
        except Exception:
            try:
                os.remove(current)
            except:
                pass
            break
        nxt = block.get("next")
        try:
            os.remove(current)
        except FileNotFoundError:
            pass
        if not nxt:
            break
        current = os.path.join(DATA_DIR, nxt)

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "username" not in session:
            flash("Inicia sesión primero.", "warning")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return decorated

def only_admin(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        username = session.get("username")
        users = read_users()
        if not username or username not in users or not users[username].get("is_admin"):
            flash("Acceso restringido: se requiere administrador.", "danger")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return decorated







@app.route("/", methods=["GET", "POST"])
def index():
    ensure_dirs()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "login":
            username = request.form.get("username").strip()
            password = request.form.get("password", "")
            users = read_users()
            if username in users and users[username]["password"] == password:
                session["username"] = username
                flash(f"Sesión iniciada como {username}", "success")
                return redirect(url_for("index"))
            else:
                flash("Usuario/contraseña inválidos.", "danger")
        elif action == "register":
            username = request.form.get("new_username").strip()
            password = request.form.get("new_password")
            if not username:
                flash("Nombre de usuario inválido.", "warning")
            else:
                users = read_users()
                if username in users:
                    flash("Usuario ya existe.", "warning")
                else:
                    users[username] = {"password": password, "is_admin": False}
                    write_users(users)
                    flash("Usuario creado. Inicia sesión.", "success")
    return render_template("index.html", username=session.get("username"))

@app.route("/logout")
def logout():
    session.pop("username", None)
    flash("Sesión cerrada.", "info")
    return redirect(url_for("index"))

@app.route("/create", methods=["GET", "POST"])
@login_required
def create():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        content = request.form.get("content", "")
        if not name:
            flash("El nombre del archivo no puede estar vacío.", "warning")
            return redirect(url_for("create"))
        fat = read_fat()
        if any(e["name"] == name for e in fat):
            flash("Ya existe un archivo con ese nombre.", "warning")
            return redirect(url_for("create"))
        # crear bloques
        first_rel, total_chars = create_blocks_from_text(content)
        entry = {
            "name": name,
            "data_path": first_rel,
            "in_trash": False,
            "size_chars": total_chars,
            "created_at": now_iso(),
            "modified_at": now_iso(),
            "deleted_at": None,
            "owner": session["username"],
            "permissions": {}
        }
        fat.append(entry)
        write_fat(fat)
        flash(f"Archivo '{name}' creado (tamaño {total_chars} caracteres).", "success")
        return redirect(url_for("list_files"))
    return render_template("create.html")

@app.route("/files")
@login_required
def list_files():
    fat = read_fat()
    visible = [e for e in fat if not e.get("in_trash", False)]
    return render_template("list.html", files=visible)

@app.route("/trash")
@login_required
def view_trash():
    fat = read_fat()
    trashed = [e for e in fat if e.get("in_trash", False)]
    return render_template("trash.html", files=trashed)

@app.route("/open/<name>")
@login_required
def open_file(name):
    e = find_fat_entry(name)
    if not e:
        flash("Archivo no existe.", "warning")
        return redirect(url_for("list_files"))

    username = session.get("username")
    if username != e["owner"]:
        perms = e.get("permissions", {}).get(username, {})
        if not perms.get("read", False):
            flash("No tienes permiso de lectura.", "danger")
            return redirect(url_for("list_files"))
    content = read_all_blocks(e.get("data_path"))
    return render_template("open.html", entry=e, content=content)

@app.route("/modify/<name>", methods=["GET", "POST"])
@login_required
def modify(name):
    e = find_fat_entry(name)
    if not e:
        flash("Archivo no existe.", "warning")
        return redirect(url_for("list_files"))
    username = session.get("username")
    if username != e["owner"]:
        perms = e.get("permissions", {}).get(username, {})
        if not perms.get("write", False):
            flash("No tienes permiso de escritura.", "danger")
            return redirect(url_for("list_files"))
    if request.method == "GET":
        current_content = read_all_blocks(e.get("data_path"))
        return render_template("modify.html", entry=e, content=current_content)
    new_content = request.form.get("content", "")
    first_rel, total_chars = create_blocks_from_text(new_content)
    delete_blocks(e.get("data_path"))
    fat = read_fat()
    for idx, ent in enumerate(fat):
        if ent["name"] == name:
            ent["data_path"] = first_rel
            ent["size_chars"] = total_chars
            ent["modified_at"] = now_iso()
            fat[idx] = ent
            break
    write_fat(fat)
    flash("Archivo modificado correctamente.", "success")
    return redirect(url_for("open_file", name=name))

@app.route("/delete/<name>", methods=["POST"])
@login_required
def delete(name):
    e = find_fat_entry(name)
    if not e:
        flash("Archivo no existe.", "warning")
        return redirect(url_for("list_files"))
    fat = read_fat()
    for idx, ent in enumerate(fat):
        if ent["name"] == name:
            ent["in_trash"] = True
            ent["deleted_at"] = now_iso()
            fat[idx] = ent
            break
    write_fat(fat)
    flash(f"'{name}' movido a la papelera.", "info")
    return redirect(url_for("list_files"))

@app.route("/recover/<name>", methods=["POST"])
@login_required
def recover(name):
    e = find_fat_entry(name)
    if not e:
        flash("Archivo no existe.", "warning")
        return redirect(url_for("view_trash"))
    fat = read_fat()
    for idx, ent in enumerate(fat):
        if ent["name"] == name:
            ent["in_trash"] = False
            ent["deleted_at"] = None
            ent["modified_at"] = now_iso()
            fat[idx] = ent
            break
    write_fat(fat)
    flash(f"'{name}' recuperado de la papelera.", "success")
    return redirect(url_for("view_trash"))

@app.route("/perms/<name>", methods=["GET", "POST"])
@login_required
def manage_permissions(name):
    e = find_fat_entry(name)
    if not e:
        flash("Archivo no existe.", "warning")
        return redirect(url_for("list_files"))
    username = session.get("username")
    if username != e["owner"]:
        flash("Solo el owner puede administrar permisos.", "danger")
        return redirect(url_for("list_files"))
    users = read_users()
    if request.method == "GET":
        return render_template("manage_permissions.html", entry=e, users=users)
    target = request.form.get("target_user")
    if not target or target not in users:
        flash("Usuario destino inválido.", "warning")
        return redirect(url_for("manage_permissions", name=name))
    readp = bool(request.form.get("perm_read"))
    writep = bool(request.form.get("perm_write"))
    fat = read_fat()
    for idx, ent in enumerate(fat):
        if ent["name"] == name:
            perms = ent.get("permissions", {})
            perms[target] = {"read": readp, "write": writep}
            ent["permissions"] = perms
            ent["modified_at"] = now_iso()
            fat[idx] = ent
            break
    write_fat(fat)
    flash("Permisos actualizados.", "success")
    return redirect(url_for("manage_permissions", name=name))

@app.route("/admin/create_user", methods=["POST"])
@only_admin
def admin_create_user():
    new_user = request.form.get("username")
    new_pass = request.form.get("password")
    users = read_users()
    if new_user in users:
        flash("Usuario ya existe.", "warning")
    else:
        users[new_user] = {"password": new_pass, "is_admin": False}
        write_users(users)
        flash("Usuario creado.", "success")
    return redirect(url_for("index"))


if __name__ == "__main__":
    ensure_dirs()
    app.run(debug=True, host="0.0.0.0", port=5000)
