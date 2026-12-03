import random
import sqlite3
import unicodedata
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

# ───────────────────────── Configuration ─────────────────────────
st.set_page_config(page_title="Maintenance · UCAC-ICAM", page_icon="🛠️", layout="wide")

TZ = ZoneInfo("Africa/Douala")
DB_PATH = "maintenance.db"
ATELIERS = ["Projet", "Système", "Automatisme", "Mécanique", "Informatique"]
SESSION_START = time(17, 15)      # début des séances du mercredi
LATE_AFTER_MIN = 15               # au-delà de 17h30 → "Retard"
WEDNESDAY = 2
ROLES = ["président", "gérant", "adjoint"]

# Gérants autorisés (email, nom, rang, atelier). Ajoute les autres ici quand tu m'envoies leurs emails et rangs.
# rang : "président", "gérant" ou "adjoint" ; atelier : un des ATELIERS ou None
MANAGERS_SEED = [
    ("ninon.ombeandonga@2030.ucac-icam.com", "Ninon Ombe Andonga", "président", "Informatique"),
    ("chekwas.thomas@2030.ucac-icam.com", "Chekwas Thomas", "président", None),
    ("joas.missamou@2030.ucac-icam.com", "Joas Missamou", "gérant", "Automatisme"),
    ("gelhs.ndiri@2030.ucac-icam.com", "Gelhs Ndiri", "gérant", "Système"),
]

CSS = """
<style>
.block-container {padding-top: 1.5rem;}
.hero {background: linear-gradient(120deg,#0f2b5b 0%,#1d5fd1 55%,#19b3a6 100%);
       padding: 1.6rem 2rem; border-radius: 18px; color: white; margin-bottom: 1.2rem;
       box-shadow: 0 8px 24px rgba(15,43,91,.25);}
.hero h1 {margin:0; font-size: 1.9rem; color:white;}
.hero p {margin:.3rem 0 0 0; opacity:.9;}
.card {background: var(--secondary-background-color); border-radius: 14px; padding: 1rem 1.2rem;
       border-left: 6px solid #1d5fd1; margin-bottom: .8rem;}
.card h4 {margin: 0 0 .3rem 0;}
.pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:.78rem;
       background:#1d5fd1; color:white; margin-right:6px;}
.pill.ok {background:#1e9e5a;} .pill.warn {background:#e08a00;} .pill.bad {background:#d64045;}
div[data-testid="stMetric"] {background: var(--secondary-background-color); padding: .8rem 1rem;
       border-radius: 14px;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ───────────────────────── Base de données ─────────────────────────
@st.cache_resource
def db():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS ateliers(id INTEGER PRIMARY KEY, nom TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS students(
            id INTEGER PRIMARY KEY, nom TEXT NOT NULL, prenom TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL, promo TEXT, telephone TEXT,
            active INTEGER DEFAULT 1, registered INTEGER DEFAULT 0, created_at TEXT);
        CREATE TABLE IF NOT EXISTS managers(
            id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, nom TEXT,
            role TEXT NOT NULL, atelier_id INTEGER, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS rotations(
            id INTEGER PRIMARY KEY, start_date TEXT NOT NULL, end_date TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assignments(
            id INTEGER PRIMARY KEY, rotation_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
            atelier_id INTEGER NOT NULL, UNIQUE(rotation_id, student_id));
        CREATE TABLE IF NOT EXISTS sessions(
            id INTEGER PRIMARY KEY, date TEXT UNIQUE NOT NULL, start_time TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attendance(
            id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
            atelier_id INTEGER NOT NULL, status TEXT NOT NULL, checked_at TEXT,
            UNIQUE(session_id, student_id));
        CREATE TABLE IF NOT EXISTS activities(
            id INTEGER PRIMARY KEY, titre TEXT NOT NULL, description TEXT, lieu TEXT,
            date_activite TEXT, deadline TEXT, sanction TEXT DEFAULT 'Avertissement',
            statut TEXT DEFAULT 'ouverte', created_by TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS participations(
            id INTEGER PRIMARY KEY, activity_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
            reponse TEXT NOT NULL, honore INTEGER, UNIQUE(activity_id, student_id));
        CREATE TABLE IF NOT EXISTS sanctions(
            id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, activity_id INTEGER,
            motif TEXT, sanction TEXT, statut TEXT DEFAULT 'en cours', created_at TEXT);
        """
    )
    for a in ATELIERS:
        c.execute("INSERT OR IGNORE INTO ateliers(nom) VALUES(?)", (a,))
    for email, nom, role, at in MANAGERS_SEED:
        r = c.execute("SELECT id FROM ateliers WHERE nom=?", (at,)).fetchone() if at else None
        c.execute("INSERT OR IGNORE INTO managers(email,nom,role,atelier_id) VALUES(?,?,?,?)",
                  (email.strip().lower(), nom, role, r["id"] if r else None))
        c.execute("UPDATE managers SET nom=?, role=?, atelier_id=? WHERE email=?",
                  (nom, role, r["id"] if r else None, email.strip().lower()))
    c.commit()
    return c


def rows(sql, p=()):
    return [dict(r) for r in db().execute(sql, p).fetchall()]


def df(sql, p=()):
    return pd.DataFrame(rows(sql, p))


def run(sql, p=()):
    c = db()
    cur = c.execute(sql, p)
    c.commit()
    return cur.lastrowid


def now():
    return datetime.now(TZ)


def today():
    return now().date()


def norm(email):
    return (email or "").strip().lower()


def _tokens(text):
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return set(t.replace("-", " ").split())


def find_student(email, nom):
    """Identifie un étudiant par email + nom (le nom saisi doit correspondre à son nom/prénom)."""
    s = rows("SELECT * FROM students WHERE email=? AND active=1", (norm(email),))
    if not s:
        return None, "Email inconnu. Vérifiez l'adresse utilisée lors de l'inscription."
    given = _tokens(nom)
    if not given:
        return None, "Veuillez indiquer votre nom."
    if not given <= (_tokens(s[0]["nom"]) | _tokens(s[0]["prenom"])):
        return None, "Le nom ne correspond pas à cet email."
    return s[0], None


def ateliers():
    return rows("SELECT * FROM ateliers ORDER BY id")


def atelier_name(aid):
    r = rows("SELECT nom FROM ateliers WHERE id=?", (aid,))
    return r[0]["nom"] if r else "—"


# ───────────────────────── Répartition ─────────────────────────
def current_rotation():
    r = rows(
        "SELECT * FROM rotations WHERE start_date<=? AND end_date>=? ORDER BY id DESC LIMIT 1",
        (today().isoformat(), today().isoformat()),
    )
    return r[0] if r else None


def student_assignment(student_id, rotation_id):
    r = rows(
        "SELECT a.atelier_id, t.nom FROM assignments a JOIN ateliers t ON t.id=a.atelier_id "
        "WHERE a.rotation_id=? AND a.student_id=?",
        (rotation_id, student_id),
    )
    return r[0] if r else None


def least_filled_atelier(rotation_id, exclude=None):
    counts = {a["id"]: 0 for a in ateliers()}
    for r in rows("SELECT atelier_id, COUNT(*) n FROM assignments WHERE rotation_id=? GROUP BY atelier_id", (rotation_id,)):
        counts[r["atelier_id"]] = r["n"]
    pool = {k: v for k, v in counts.items() if k != exclude} or counts
    m = min(pool.values())
    return random.choice([k for k, v in pool.items() if v == m])


def create_rotation(days):
    """Nouvelle répartition aléatoire et équilibrée ; évite de remettre l'étudiant dans son atelier précédent."""
    t = today()
    prev_rot = rows("SELECT id FROM rotations ORDER BY id DESC LIMIT 1")
    prev = {}
    if prev_rot:
        prev = {r["student_id"]: r["atelier_id"] for r in rows(
            "SELECT student_id, atelier_id FROM assignments WHERE rotation_id=?", (prev_rot[0]["id"],))}
    run("UPDATE rotations SET end_date=? WHERE end_date>=?", ((t - timedelta(days=1)).isoformat(), t.isoformat()))
    rid = run("INSERT INTO rotations(start_date,end_date) VALUES(?,?)",
              (t.isoformat(), (t + timedelta(days=days - 1)).isoformat()))
    ids = [r["id"] for r in rows("SELECT id FROM students WHERE active=1")]
    random.shuffle(ids)
    at_ids = [a["id"] for a in ateliers()]
    cap = -(-len(ids) // len(at_ids)) if ids else 0
    counts = {a: 0 for a in at_ids}
    for sid in ids:
        options = [a for a in at_ids if counts[a] < cap]
        pref = [a for a in options if a != prev.get(sid)] or options
        m = min(counts[a] for a in pref)
        choice = random.choice([a for a in pref if counts[a] == m])
        counts[choice] += 1
        run("INSERT INTO assignments(rotation_id,student_id,atelier_id) VALUES(?,?,?)", (rid, sid, choice))
    return rid


def assign_student(student_id, atelier_id=None):
    rot = current_rotation()
    if not rot:
        return None
    atelier_id = atelier_id or least_filled_atelier(rot["id"])
    run("INSERT OR REPLACE INTO assignments(rotation_id,student_id,atelier_id) VALUES(?,?,?)",
        (rot["id"], student_id, atelier_id))
    return atelier_id


def add_student(nom, prenom, email, promo, tel, atelier_id=None):
    email = norm(email)
    if not (nom.strip() and prenom.strip() and "@" in email):
        return False, "Nom, prénom et email valide obligatoires."
    if rows("SELECT 1 FROM students WHERE email=?", (email,)):
        return False, "Cet email existe déjà dans le service."
    sid = run("INSERT INTO students(nom,prenom,email,promo,telephone,created_at) VALUES(?,?,?,?,?,?)",
              (nom.strip().upper(), prenom.strip().title(), email, promo, tel, now().isoformat()))
    aid = assign_student(sid, atelier_id)
    if aid:
        return True, f"{prenom.title()} {nom.upper()} ajouté(e) et affecté(e) à l'atelier {atelier_name(aid)}."
    return True, "Étudiant ajouté. Lancez une répartition pour l'affecter à un atelier."


# ───────────────────────── Séances & présence ─────────────────────────
def get_session(date_iso=None):
    date_iso = date_iso or today().isoformat()
    r = rows("SELECT * FROM sessions WHERE date=?", (date_iso,))
    if r:
        return r[0]
    sid = run("INSERT INTO sessions(date,start_time) VALUES(?,?)", (date_iso, SESSION_START.strftime("%H:%M")))
    return rows("SELECT * FROM sessions WHERE id=?", (sid,))[0]


def check_in(email, nom, atelier_id):
    s, err = find_student(email, nom)
    if err:
        return "error", err
    rot = current_rotation()
    if not rot:
        return "error", "Aucune répartition en cours. Prévenez le gérant."
    ass = student_assignment(s["id"], rot["id"])
    if not ass:
        return "error", f"{s['prenom']}, vous n'êtes affecté(e) à aucun atelier."
    if ass["atelier_id"] != atelier_id:
        return "error", f"{s['prenom']}, vous êtes affecté(e) à l'atelier **{ass['nom']}**, pas à celui-ci."
    sess = get_session()
    if rows("SELECT 1 FROM attendance WHERE session_id=? AND student_id=?", (sess["id"], s["id"])):
        return "info", f"{s['prenom']} {s['nom']} a déjà confirmé sa présence."
    n = now()
    limit = datetime.combine(n.date(), SESSION_START, TZ) + timedelta(minutes=LATE_AFTER_MIN)
    status = "Retard" if n > limit else "Présent"
    run("INSERT INTO attendance(session_id,student_id,atelier_id,status,checked_at) VALUES(?,?,?,?,?)",
        (sess["id"], s["id"], atelier_id, status, n.isoformat()))
    return "success", f"✅ {s['prenom']} {s['nom']} — {status} à {n.strftime('%H:%M')}"


def next_wednesday():
    d = today()
    return d + timedelta(days=(WEDNESDAY - d.weekday()) % 7)


def stats_students():
    total = rows("SELECT COUNT(*) n FROM sessions")[0]["n"]
    st_df = df("SELECT id, nom, prenom, email, promo FROM students WHERE active=1")
    if st_df.empty:
        return st_df, total
    a = df("SELECT student_id, SUM(status='Présent') p, SUM(status='Retard') r, SUM(status='Excusé') e "
           "FROM attendance GROUP BY student_id")
    st_df = st_df.merge(a, how="left", left_on="id", right_on="student_id").fillna(0)
    for c in ("p", "r", "e"):
        st_df[c] = st_df[c].astype(int)
    st_df["Absences"] = (total - st_df.p - st_df.r - st_df.e).clip(lower=0)
    st_df["Taux %"] = ((st_df.p + st_df.r) / total * 100).round(0) if total else 0
    st_df = st_df.rename(columns={"p": "Présences", "r": "Retards", "e": "Excusés"})
    return st_df.drop(columns=["student_id"]), total


def hero(title, sub):
    st.markdown(f'<div class="hero"><h1>{title}</h1><p>{sub}</p></div>', unsafe_allow_html=True)


# ═════════════════════════ ESPACE ÉTUDIANT ═════════════════════════
def student_space():
    hero("🛠️ Service Maintenance", "Espace étudiant · UCAC-ICAM")
    tab1, tab2, tab3, tab4 = st.tabs(["📝 Inscription", "🏭 Mon atelier", "🎯 Activités", "📊 Mes présences"])

    with tab1:
        st.caption("Utilisez l'email communiqué à votre gérant. Vous devez déjà figurer dans la liste du service.")
        with st.form("reg"):
            nom = st.text_input("Votre nom")
            email = st.text_input("Email d'inscription")
            tel = st.text_input("Téléphone (optionnel)")
            ok = st.form_submit_button("Confirmer mon inscription", type="primary")
        if ok:
            s, err = find_student(email, nom)
            if err:
                st.error(err + " Sinon, contactez le gérant de votre atelier pour être ajouté(e).")
            else:
                run("UPDATE students SET registered=1, telephone=COALESCE(NULLIF(?, ''), telephone) WHERE id=?",
                    (tel.strip(), s["id"]))
                st.success(f"Bienvenue {s['prenom']} {s['nom']} ! Votre inscription est confirmée.")

    with tab2:
        c1, c2 = st.columns(2)
        nom = c1.text_input("Votre nom", key="nom_atelier")
        email = c2.text_input("Votre email", key="mail_atelier")
        if email and nom:
            st_, err = find_student(email, nom)
            s = [st_] if st_ else []
            rot = current_rotation()
            if err:
                st.error(err)
            elif not rot:
                st.warning("Aucune répartition en cours.")
            else:
                a = student_assignment(s[0]["id"], rot["id"])
                if a:
                    st.markdown(f'<div class="card"><h4>Atelier {a["nom"]}</h4>'
                                f'Du {rot["start_date"]} au {rot["end_date"]} · séance chaque mercredi à 17h15</div>',
                                unsafe_allow_html=True)
                else:
                    st.warning("Vous n'êtes pas encore affecté(e) à un atelier.")

    with tab3:
        c1, c2 = st.columns(2)
        nom = c1.text_input("Votre nom", key="nom_act")
        email = c2.text_input("Votre email", key="mail_act")
        s = []
        if email and nom:
            st_, err = find_student(email, nom)
            s = [st_] if st_ else []
            if err:
                st.error(err)
        acts = rows("SELECT * FROM activities WHERE statut='ouverte' ORDER BY date_activite")
        if not acts:
            st.info("Aucune activité ouverte pour le moment.")
        for a in acts:
            st.markdown(f'<div class="card"><h4>{a["titre"]}</h4>{a["description"] or ""}<br>'
                        f'<span class="pill">📅 {a["date_activite"] or "à venir"}</span>'
                        f'<span class="pill">📍 {a["lieu"] or "—"}</span>'
                        f'<span class="pill warn">⏳ réponse avant le {a["deadline"] or "—"}</span>'
                        f'<span class="pill bad">Sanction : {a["sanction"]}</span></div>', unsafe_allow_html=True)
            if s:
                cur = rows("SELECT reponse FROM participations WHERE activity_id=? AND student_id=?", (a["id"], s[0]["id"]))
                st.caption(f"Votre réponse actuelle : **{cur[0]['reponse']}**" if cur else "Vous n'avez pas encore répondu.")
                expired = a["deadline"] and a["deadline"] < today().isoformat()
                c1, c2, _ = st.columns([1, 1, 4])
                if expired:
                    st.warning("Délai de réponse dépassé.")
                else:
                    if c1.button("✅ Je participe", key=f"y{a['id']}"):
                        run("INSERT OR REPLACE INTO participations(activity_id,student_id,reponse) VALUES(?,?,'oui')",
                            (a["id"], s[0]["id"]))
                        st.rerun()
                    if c2.button("❌ Je ne participe pas", key=f"n{a['id']}"):
                        run("INSERT OR REPLACE INTO participations(activity_id,student_id,reponse) VALUES(?,?,'non')",
                            (a["id"], s[0]["id"]))
                        st.rerun()
        if acts:
            st.caption("⚠️ Si vous répondez « oui » et ne remplissez pas votre obligation, la sanction prévue s'applique.")

    with tab4:
        c1, c2 = st.columns(2)
        nom = c1.text_input("Votre nom", key="nom_pres")
        email = c2.text_input("Votre email", key="mail_pres")
        if email and nom:
            st_, err = find_student(email, nom)
            s = [st_] if st_ else []
            if err:
                st.error(err)
            else:
                h = df("SELECT se.date Date, t.nom Atelier, a.status Statut FROM attendance a "
                       "JOIN sessions se ON se.id=a.session_id JOIN ateliers t ON t.id=a.atelier_id "
                       "WHERE a.student_id=? ORDER BY se.date DESC", (s[0]["id"],))
                st.dataframe(h, use_container_width=True, hide_index=True) if not h.empty else st.info("Aucune présence enregistrée.")
                sa = df("SELECT motif Motif, sanction Sanction, statut Statut FROM sanctions WHERE student_id=?", (s[0]["id"],))
                if not sa.empty:
                    st.subheader("Mes sanctions")
                    st.dataframe(sa, use_container_width=True, hide_index=True)


# ═════════════════════════ ESPACE GÉRANT ═════════════════════════
def rank_label(user):
    if user["role"] == "président":
        label = "Président du service"
        if user.get("atelier_id"):
            label += f" · Gérant de l'atelier {atelier_name(user['atelier_id'])}"
        return label
    label = user["role"].capitalize()
    if user.get("atelier_id"):
        label += f" de l'atelier {atelier_name(user['atelier_id'])}"
    return label


def login():
    hero("🔐 Espace gérants", "Connexion par adresse email")
    with st.form("login"):
        email = st.text_input("Votre adresse email")
        ok = st.form_submit_button("Se connecter", type="primary")
    if ok:
        m = rows("SELECT * FROM managers WHERE email=? AND active=1", (norm(email),))
        if not m:
            st.error("Email non autorisé.")
        else:
            st.session_state["user"] = m[0]
            st.session_state["welcome"] = True
            st.rerun()


def page_dashboard():
    hero("📊 Tableau de bord", f"Aujourd'hui : {today().strftime('%A %d %B %Y')}")
    rot = current_rotation()
    n_st = rows("SELECT COUNT(*) n FROM students WHERE active=1")[0]["n"]
    n_reg = rows("SELECT COUNT(*) n FROM students WHERE active=1 AND registered=1")[0]["n"]
    c = st.columns(4)
    c[0].metric("Étudiants actifs", n_st)
    c[1].metric("Inscrits sur l'app", n_reg)
    c[2].metric("Rotation en cours", f"jusqu'au {rot['end_date']}" if rot else "Aucune")
    c[3].metric("Prochaine séance", f"{next_wednesday().strftime('%d/%m')} · 17h15")
    if not rot:
        st.warning("Aucune répartition en cours : allez dans « Répartition » pour en lancer une.")
    elif rot["end_date"] == today().isoformat():
        st.info("La rotation se termine aujourd'hui : prévoyez une nouvelle répartition.")

    left, right = st.columns(2)
    if rot:
        d = df("SELECT t.nom Atelier, COUNT(a.id) Effectif FROM ateliers t "
               "LEFT JOIN assignments a ON a.atelier_id=t.id AND a.rotation_id=? GROUP BY t.id", (rot["id"],))
        left.subheader("Effectif par atelier")
        left.bar_chart(d.set_index("Atelier"))
    d2 = df("SELECT t.nom Atelier, SUM(a.status IN ('Présent','Retard')) Présences FROM ateliers t "
            "LEFT JOIN attendance a ON a.atelier_id=t.id GROUP BY t.id")
    right.subheader("Présences cumulées par atelier")
    right.bar_chart(d2.fillna(0).set_index("Atelier"))

    sdf, total = stats_students()
    if total and not sdf.empty:
        st.subheader("Étudiants les plus assidus / à surveiller")
        a, b = st.columns(2)
        a.dataframe(sdf.sort_values("Taux %", ascending=False).head(5)[["nom", "prenom", "Taux %"]],
                    hide_index=True, use_container_width=True)
        b.dataframe(sdf.sort_values("Taux %").head(5)[["nom", "prenom", "Absences", "Taux %"]],
                    hide_index=True, use_container_width=True)


def page_pointage(user):
    hero("✅ Pointage des présences", "Les étudiants saisissent leur email d'inscription")
    ats = ateliers()
    names = [a["nom"] for a in ats]
    default = names.index(atelier_name(user["atelier_id"])) if user.get("atelier_id") in [a["id"] for a in ats] else 0
    nom_at = st.selectbox("Atelier", names, index=default)
    aid = next(a["id"] for a in ats if a["nom"] == nom_at)
    sess = get_session()
    if today().weekday() != WEDNESDAY:
        st.info("Aujourd'hui n'est pas un mercredi : la séance créée sera exceptionnelle.")
    st.caption(f"Séance du {sess['date']} · début {sess['start_time']} · retard après "
               f"{(datetime.combine(today(), SESSION_START) + timedelta(minutes=LATE_AFTER_MIN)).strftime('%H:%M')}")

    with st.form("checkin", clear_on_submit=True):
        c1, c2 = st.columns(2)
        nom_e = c1.text_input("🧑 Étudiant : votre nom")
        email = c2.text_input("📧 Votre adresse email d'inscription", placeholder="prenom.nom@exemple.com")
        go = st.form_submit_button("Confirmer ma présence", type="primary")
    if go:
        kind, msg = check_in(email, nom_e, aid)
        getattr(st, kind)(msg)

    rot = current_rotation()
    if not rot:
        return
    d = df("SELECT s.id, s.nom, s.prenom, COALESCE(p.status,'Absent (non pointé)') Statut, p.checked_at "
           "FROM assignments a JOIN students s ON s.id=a.student_id "
           "LEFT JOIN attendance p ON p.student_id=s.id AND p.session_id=? "
           "WHERE a.rotation_id=? AND a.atelier_id=? ORDER BY s.nom", (sess["id"], rot["id"], aid))
    n_ok = int(d["Statut"].isin(["Présent", "Retard", "Excusé"]).sum()) if not d.empty else 0
    st.progress(n_ok / len(d) if len(d) else 0.0, text=f"{n_ok}/{len(d)} étudiants pointés")
    st.dataframe(d.drop(columns=["id"]), hide_index=True, use_container_width=True)

    pending = d[d["Statut"].str.startswith("Absent")] if not d.empty else d
    if not pending.empty:
        with st.expander("Marquer manuellement (excusé, présent…)"):
            who = st.multiselect("Étudiants", pending["id"].tolist(),
                                 format_func=lambda i: " ".join(pending[pending.id == i][["nom", "prenom"]].iloc[0]))
            status = st.selectbox("Statut", ["Excusé", "Présent", "Retard"])
            if st.button("Appliquer") and who:
                for i in who:
                    run("INSERT OR REPLACE INTO attendance(session_id,student_id,atelier_id,status,checked_at) "
                        "VALUES(?,?,?,?,?)", (sess["id"], i, aid, status, now().isoformat()))
                st.rerun()


def page_students(user):
    hero("👥 Étudiants du service", "Ajout, répartition immédiate et suivi")
    with st.expander("➕ Ajouter un nouvel étudiant", expanded=True):
        with st.form("add_st", clear_on_submit=True):
            c1, c2 = st.columns(2)
            nom = c1.text_input("Nom")
            prenom = c2.text_input("Prénom")
            email = c1.text_input("Email")
            promo = c2.text_input("Filière / Promotion")
            tel = c1.text_input("Téléphone")
            choix = c2.selectbox("Atelier", ["🎲 Aléatoire (le moins rempli)"] + [a["nom"] for a in ateliers()])
            ok = st.form_submit_button("Ajouter et répartir", type="primary")
        if ok:
            aid = None if choix.startswith("🎲") else next(a["id"] for a in ateliers() if a["nom"] == choix)
            success, msg = add_student(nom, prenom, email, promo, tel, aid)
            (st.success if success else st.error)(msg)

    with st.expander("📥 Importer une liste CSV (nom, prenom, email, promo, telephone)"):
        f = st.file_uploader("Fichier CSV", type="csv")
        if f and st.button("Importer"):
            imp = pd.read_csv(f).fillna("")
            n = 0
            for _, r in imp.iterrows():
                n += add_student(str(r.get("nom", "")), str(r.get("prenom", "")), str(r.get("email", "")),
                                 str(r.get("promo", "")), str(r.get("telephone", "")))[0]
            st.success(f"{n} étudiant(s) importé(s).")

    rot = current_rotation()
    d = df("SELECT s.id, s.nom, s.prenom, s.email, s.promo, s.telephone, "
           "CASE s.registered WHEN 1 THEN 'oui' ELSE 'non' END inscrit, t.nom atelier "
           "FROM students s LEFT JOIN assignments a ON a.student_id=s.id AND a.rotation_id=? "
           "LEFT JOIN ateliers t ON t.id=a.atelier_id WHERE s.active=1 ORDER BY s.nom",
           (rot["id"] if rot else -1,))
    q = st.text_input("🔎 Rechercher")
    if q and not d.empty:
        d = d[d.apply(lambda r: q.lower() in " ".join(map(str, r.values)).lower(), axis=1)]
    st.dataframe(d.drop(columns=["id"]) if not d.empty else d, hide_index=True, use_container_width=True)

    if not d.empty:
        with st.expander("Modifier l'atelier / retirer un étudiant"):
            sid = st.selectbox("Étudiant", d["id"].tolist(),
                               format_func=lambda i: " ".join(d[d.id == i][["nom", "prenom"]].iloc[0]))
            c1, c2 = st.columns(2)
            new_at = c1.selectbox("Nouvel atelier", [a["nom"] for a in ateliers()])
            if c1.button("Changer d'atelier") and rot:
                assign_student(sid, next(a["id"] for a in ateliers() if a["nom"] == new_at))
                st.rerun()
            if c2.button("Retirer du service", type="secondary"):
                run("UPDATE students SET active=0 WHERE id=?", (sid,))
                st.rerun()


def page_repartition():
    hero("🎲 Répartition des ateliers", "Aléatoire, équilibrée, sans doublon dans un atelier")
    rot = current_rotation()
    if rot:
        st.success(f"Rotation en cours : du {rot['start_date']} au {rot['end_date']}")
    days = st.slider("Durée avant le prochain changement (jours)", 3, 4, 4)
    st.caption("Chaque étudiant est dans un seul atelier par rotation et change d'atelier à la rotation suivante "
               "quand c'est possible.")
    if st.button("🔀 Lancer une nouvelle répartition", type="primary"):
        create_rotation(days)
        st.rerun()
    rot = current_rotation()
    if rot:
        cols = st.columns(len(ATELIERS))
        for col, a in zip(cols, ateliers()):
            m = df("SELECT s.nom, s.prenom FROM assignments x JOIN students s ON s.id=x.student_id "
                   "WHERE x.rotation_id=? AND x.atelier_id=? ORDER BY s.nom", (rot["id"], a["id"]))
            with col:
                st.markdown(f"**{a['nom']}** · {len(m)}")
                for _, r in m.iterrows():
                    st.write(f"• {r['nom']} {r['prenom']}")


def page_activities(user):
    hero("🎯 Activités de l'école", "Publiées par le président · participation des étudiants")
    is_pres = user["role"] == "président"
    if is_pres:
        with st.expander("➕ Nouvelle activité"):
            with st.form("new_act", clear_on_submit=True):
                titre = st.text_input("Titre")
                desc = st.text_area("Description")
                c1, c2, c3 = st.columns(3)
                lieu = c1.text_input("Lieu")
                d_act = c2.date_input("Date de l'activité")
                dl = c3.date_input("Réponse avant le")
                sanc = st.text_input("Sanction en cas de manquement", value="Avertissement")
                ok = st.form_submit_button("Publier", type="primary")
            if ok and titre.strip():
                run("INSERT INTO activities(titre,description,lieu,date_activite,deadline,sanction,created_by,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?)", (titre, desc, lieu, d_act.isoformat(), dl.isoformat(), sanc,
                                                user["email"], now().isoformat()))
                st.rerun()
    else:
        st.caption("Seul le président publie les activités.")

    for a in rows("SELECT * FROM activities ORDER BY id DESC"):
        resp = df("SELECT s.id, s.nom, s.prenom, p.reponse, p.honore FROM participations p "
                  "JOIN students s ON s.id=p.student_id WHERE p.activity_id=?", (a["id"],))
        yes = resp[resp.reponse == "oui"] if not resp.empty else resp
        badge = "ok" if a["statut"] == "ouverte" else "bad"
        with st.expander(f"{a['titre']} · {a['date_activite']} · {a['statut']}"):
            st.markdown(f'<span class="pill {badge}">{a["statut"]}</span> {a["description"] or ""}', unsafe_allow_html=True)
            c = st.columns(3)
            c[0].metric("Oui", len(yes))
            c[1].metric("Non", 0 if resp.empty else int((resp.reponse == "non").sum()))
            c[2].metric("Sans réponse", rows("SELECT COUNT(*) n FROM students WHERE active=1")[0]["n"] - len(resp))
            if not resp.empty:
                st.dataframe(resp.drop(columns=["id"]), hide_index=True, use_container_width=True)
            if a["statut"] == "ouverte" and not yes.empty:
                st.markdown("**Clôture** : cochez ceux qui ont rempli leur obligation. Les autres inscrits « oui » seront sanctionnés.")
                done = st.multiselect("Obligation remplie", yes["id"].tolist(), key=f"done{a['id']}",
                                      format_func=lambda i: " ".join(yes[yes.id == i][["nom", "prenom"]].iloc[0]))
                if st.button("Clôturer et appliquer les sanctions", key=f"close{a['id']}"):
                    for sid in yes["id"].tolist():
                        ok_ = sid in done
                        run("UPDATE participations SET honore=? WHERE activity_id=? AND student_id=?",
                            (int(ok_), a["id"], sid))
                        if not ok_:
                            run("INSERT INTO sanctions(student_id,activity_id,motif,sanction,created_at) VALUES(?,?,?,?,?)",
                                (sid, a["id"], f"Absent à l'activité « {a['titre']} » malgré son engagement",
                                 a["sanction"], now().isoformat()))
                    run("UPDATE activities SET statut='clôturée' WHERE id=?", (a["id"],))
                    st.rerun()
            elif a["statut"] == "ouverte":
                if st.button("Clôturer sans sanction", key=f"cl0{a['id']}"):
                    run("UPDATE activities SET statut='clôturée' WHERE id=?", (a["id"],))
                    st.rerun()


def page_sanctions():
    hero("⚖️ Sanctions", "Suivi des manquements aux activités")
    d = df("SELECT x.id, s.nom, s.prenom, x.motif, x.sanction, x.statut, x.created_at "
           "FROM sanctions x JOIN students s ON s.id=x.student_id ORDER BY x.id DESC")
    if d.empty:
        st.info("Aucune sanction.")
        return
    st.dataframe(d.drop(columns=["id"]), hide_index=True, use_container_width=True)
    sid = st.selectbox("Sanction", d["id"].tolist(),
                       format_func=lambda i: f"{d[d.id == i].nom.iloc[0]} – {d[d.id == i].motif.iloc[0][:50]}")
    new = st.selectbox("Statut", ["en cours", "exécutée", "levée"])
    if st.button("Mettre à jour"):
        run("UPDATE sanctions SET statut=? WHERE id=?", (new, sid))
        st.rerun()


def page_history():
    hero("📚 Historique & exports", "Assiduité par étudiant et téléchargement des données")
    sdf, total = stats_students()
    st.caption(f"{total} séance(s) enregistrée(s)")
    if not sdf.empty:
        st.dataframe(sdf.drop(columns=["id"]), hide_index=True, use_container_width=True)
        st.download_button("⬇️ Exporter l'assiduité (CSV)", sdf.to_csv(index=False).encode("utf-8-sig"),
                           "assiduite.csv", "text/csv")
    h = df("SELECT se.date Date, t.nom Atelier, s.nom Nom, s.prenom Prénom, a.status Statut, a.checked_at Heure "
           "FROM attendance a JOIN sessions se ON se.id=a.session_id JOIN students s ON s.id=a.student_id "
           "JOIN ateliers t ON t.id=a.atelier_id ORDER BY se.date DESC, t.nom, s.nom")
    st.subheader("Détail des présences")
    st.dataframe(h, hide_index=True, use_container_width=True)
    if not h.empty:
        st.download_button("⬇️ Exporter le détail (CSV)", h.to_csv(index=False).encode("utf-8-sig"),
                           "presences.csv", "text/csv")


def page_managers(user):
    hero("🧑‍💼 Gérants & adjoints", "Qui a accès à l'application")
    if user["role"] != "président":
        st.warning("Réservé au président.")
        return
    with st.form("add_m", clear_on_submit=True):
        c1, c2 = st.columns(2)
        nom = c1.text_input("Nom")
        email = c2.text_input("Email")
        role = c1.selectbox("Rôle", ROLES[1:])
        at = c2.selectbox("Atelier", [a["nom"] for a in ateliers()])
        ok = st.form_submit_button("Ajouter", type="primary")
    if ok and "@" in email:
        aid = next(a["id"] for a in ateliers() if a["nom"] == at)
        try:
            run("INSERT INTO managers(email,nom,role,atelier_id) VALUES(?,?,?,?)", (norm(email), nom, role, aid))
        except sqlite3.IntegrityError:
            st.error("Cet email est déjà enregistré.")
        st.rerun()
    d = df("SELECT m.id, m.nom, m.email, m.role, t.nom atelier, m.active FROM managers m "
           "LEFT JOIN ateliers t ON t.id=m.atelier_id")
    st.dataframe(d.drop(columns=["id"]), hide_index=True, use_container_width=True)
    if len(d) > 1:
        mid = st.selectbox("Activer / désactiver", d["id"].tolist(),
                           format_func=lambda i: d[d.id == i].email.iloc[0])
        if st.button("Basculer l'accès"):
            run("UPDATE managers SET active = 1 - active WHERE id=? AND role<>'président'", (mid,))
            st.rerun()


def manager_space():
    user = st.session_state.get("user")
    if not user:
        return login()
    if st.session_state.pop("welcome", False):
        st.toast(f"Bienvenue {user['nom'] or user['email']} !", icon="👋")
        st.balloons()
    st.sidebar.success(f"👋 Bienvenue {user['nom'] or user['email']}\n\n**{rank_label(user)}**")
    if st.sidebar.button("Se déconnecter"):
        st.session_state.pop("user")
        st.rerun()
    pages = {
        "📊 Tableau de bord": page_dashboard,
        "✅ Pointage": lambda: page_pointage(user),
        "👥 Étudiants": lambda: page_students(user),
        "🎲 Répartition": page_repartition,
        "🎯 Activités": lambda: page_activities(user),
        "⚖️ Sanctions": page_sanctions,
        "📚 Historique": page_history,
        "🧑‍💼 Gérants": lambda: page_managers(user),
    }
    choice = st.sidebar.radio("Navigation", list(pages))
    pages[choice]()


# ───────────────────────── Routage ─────────────────────────
st.sidebar.title("🛠️ Maintenance")
st.sidebar.caption("UCAC-ICAM")
mode = st.sidebar.radio("Espace", ["🎓 Étudiant", "🔐 Gérant / Adjoint"])
st.sidebar.divider()
student_space() if mode.startswith("🎓") else manager_space()
