#!/usr/bin/env python3
"""Headless-Prüfung der Hintergrundmusik aus Issue #133.

Startet den statischen Server selbst und läuft komplett im Vordergrund —
siehe CLAUDE.md: "Run the verification in the foreground. Never
run_in_background."

    python3 tools/verify_musik.py                  # Port 8850
    python3 tools/verify_musik.py --shot bild.png  # plus Screenshot der Szene
"""
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8850
URL = f"http://127.0.0.1:{PORT}/"

SEED = {"floors": 10, "rooms": {}, "nuts": 99, "bridge": True, "garden": True,
        "night": False, "cutaway": False, "fulfilled": {}, "wallpaper": {}, "flooring": {}}

TAG1, TAG2 = "tag-titelmelodie", "tag-forest-adventure"
NACHT, PARTY = "nacht-starry-night", "party-froggy-polka"

failures = []


def check(ok, label):
    print(("  OK   " if ok else "  FAIL ") + label)
    if not ok:
        failures.append(label)


def wait_port(port, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), 0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def musik(page):
    return page.evaluate("() => window.wipfelkratzer.musik()")


def laeuft(page, name, sek=1.5):
    """Spielt das Lied wirklich? Nicht pausiert und currentTime wächst.
    Wartet zuerst bis zu 8 s, bis das Lied überhaupt angelaufen ist (Laden)."""
    try:
        page.wait_for_function("n => { const l = window.wipfelkratzer.musik().lieder[n]; return l && l.t > 0; }",
                               arg=name, timeout=8000)
    except Exception:
        pass
    a = musik(page)["lieder"].get(name)
    page.wait_for_timeout(int(sek * 1000))
    b = musik(page)["lieder"].get(name)
    return bool(a and b and not b["paused"] and b["t"] > a["t"]), b


def hinweis_sichtbar(page):
    return page.evaluate("() => { const h = document.getElementById('musik-hinweis');"
                         " return !!h && !h.classList.contains('hidden'); }")


def intro_weg(page):
    return page.evaluate("() => document.getElementById('intro').classList.contains('hidden')")


def gesperrt(p):
    """Browser ohne Autoplay-Erlaubnis: vor dem ersten Tippen bleibt es still,
    das erste Tippen irgendwo aufs Startbild startet die Musik."""
    print("[Startbild ohne Autoplay]")
    browser = p.chromium.launch(args=["--autoplay-policy=user-gesture-required"])
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error"
            and "Failed to load resource" not in m.text else None)
    page.add_init_script("localStorage.setItem('wipfelkratzer-v1', " + json.dumps(json.dumps(SEED)) + ");")
    page.goto(URL, wait_until="networkidle")
    page.wait_for_function("() => !!window.wipfelkratzer")
    check(musik(page)["akt"] is None, "vor dem ersten Tippen läuft nichts")
    check(hinweis_sichtbar(page), "Hinweis «Tippen für Musik» ist sichtbar")
    page.click("#intro h1")
    ok, st = laeuft(page, TAG1)
    check(ok, f"Tippen aufs Startbild startet {TAG1} ({st})")
    check(not hinweis_sichtbar(page), "Hinweis verschwindet, sobald die Musik läuft")
    check(not intro_weg(page), "Startbild bleibt dabei offen")
    check(not errors, f"keine Seitenfehler ({errors})")
    browser.close()


def run(shot):
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT)],
                           cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_port(PORT):
            print("Server kam nicht hoch"); return 1
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            errors, requests = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error"
                    and "Failed to load resource" not in m.text else None)
            # Fremde Server (Analytics, Fonts) sind hier egal, nur eigene Dateien zählen.
            page.on("response", lambda r: errors.append(f"{r.status} {r.url}")
                    if r.status >= 400 and r.url.startswith(URL) else None)
            page.on("response", lambda r: print(f"  (extern {r.status} {r.url})")
                    if r.status >= 400 and not r.url.startswith(URL) else None)
            page.on("request", lambda r: requests.append(r.url) if "/music/" in r.url else None)
            # Zählt erzeugte Oszillatoren — daran sieht man, dass Geräusche spielen.
            page.add_init_script(
                "localStorage.setItem('wipfelkratzer-v1', " + json.dumps(json.dumps(SEED)) + ");"
                "window.__osc = 0; const o = AudioContext.prototype.createOscillator;"
                "AudioContext.prototype.createOscillator = function () { window.__osc++; return o.call(this); };")
            page.goto(URL, wait_until="networkidle")
            page.wait_for_function("() => !!window.wipfelkratzer")

            print("[Start]")
            # Der Browser erlaubt Autoplay: die Musik läuft schon auf dem Startbild.
            check(not intro_weg(page), "Startbild ist offen")
            ok, st = laeuft(page, TAG1)
            check(ok, f"{TAG1} spielt schon auf dem Startbild, ohne Klick ({st})")
            check(not hinweis_sichtbar(page), "mit Autoplay kein Musik-Hinweis")
            page.click("#btn-start")
            page.wait_for_timeout(1500)
            check(musik(page)["akt"] == TAG1, f"nach dem Klick läuft weiter {TAG1}")
            ok, st = laeuft(page, TAG1)
            check(ok, f"{TAG1} spielt ({st})")
            names = {u.rsplit("/", 1)[-1] for u in requests}
            check(names == {TAG1 + ".mp3"}, f"beim Start nur ein Lied angefragt ({names})")

            print("[Nacht]")
            page.evaluate("() => window.wipfelkratzer.setNight(true)")
            page.wait_for_timeout(1600)
            m = musik(page)
            check(m["akt"] == NACHT, f"Nacht: {NACHT} (ist {m['akt']})")
            ok, st = laeuft(page, NACHT)
            check(ok, f"{NACHT} spielt ({st})")
            check(musik(page)["lieder"][TAG1]["paused"], "Tageslied nach dem Überblenden pausiert")
            tag_t = musik(page)["lieder"][TAG1]["t"]

            print("[Party]")
            page.evaluate("() => document.getElementById('btn-party').click()")
            page.wait_for_timeout(1600)
            check(musik(page)["akt"] == PARTY, f"Party: {PARTY}")
            ok, st = laeuft(page, PARTY)
            check(ok, f"{PARTY} spielt ({st})")
            check(musik(page)["lieder"][NACHT]["paused"], "Nachtlied während der Party pausiert")
            page.evaluate("() => document.getElementById('btn-party').click()")
            page.wait_for_timeout(1600)
            check(musik(page)["akt"] == NACHT, "nach der Party (Nacht bleibt): wieder Nachtlied")
            ok, st = laeuft(page, NACHT)
            check(ok, f"{NACHT} spielt wieder ({st})")

            print("[Tag zurück]")
            page.evaluate("() => window.wipfelkratzer.setNight(false)")
            page.wait_for_timeout(1600)
            m = musik(page)
            check(m["akt"] == TAG1, f"Tag: Playlist geht weiter mit {TAG1} (ist {m['akt']})")
            ok, st = laeuft(page, TAG1)
            check(ok and st["t"] > tag_t, f"{TAG1} spielt ab {tag_t:.1f}s weiter ({st})")

            print("[Playlist]")
            # http.server kann keine Range-Anfragen, Spulen ans Ende geht hier also
            # nicht — das Ende wird nachgestellt: anhalten, dann 'ended' auslösen.
            page.evaluate(f"() => {{ const e = window.wipfelkratzer.musikEl('{TAG1}'); e.pause(); e.dispatchEvent(new Event('ended')); }}")
            page.wait_for_timeout(2500)
            check(musik(page)["akt"] == TAG2, f"nach dem Ende von {TAG1}: {TAG2} (ist {musik(page)['akt']})")
            ok, st = laeuft(page, TAG2)
            check(ok, f"{TAG2} spielt ({st})")

            print("[Musik aus]")
            page.click("#btn-music")
            page.wait_for_timeout(1600)
            m = musik(page)
            check(m["an"] is False and m["akt"] is None, "Musik aus: kein Lied aktiv")
            check(all(l["paused"] for l in m["lieder"].values()), "Musik aus: alle Lieder pausiert")
            check(m["ctx"] == "running", f"AudioContext läuft weiter ({m['ctx']})")
            before = page.evaluate("() => window.__osc")
            page.evaluate("() => document.getElementById('btn-splash-stay').click()")  # sfx.pop()
            check(page.evaluate("() => window.__osc") > before, "Geräusch (pop) spielt bei Musik aus")
            page.click("#btn-music")
            page.wait_for_timeout(1600)
            check(musik(page)["akt"] == TAG2, "Musik an: das Tageslied läuft wieder")
            ok, st = laeuft(page, TAG2)
            check(ok, f"{TAG2} spielt wieder ({st})")

            if shot:
                page.screenshot(path=shot)
                print(f"  Screenshot: {shot}")
            check(not errors, f"keine Seitenfehler ({errors})")
            browser.close()
            gesperrt(p)
    finally:
        srv.terminate()
        srv.wait(5)
    print("FAIL" if failures else "ALLES OK", len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    sys.exit(run(a[a.index("--shot") + 1] if "--shot" in a else None))
