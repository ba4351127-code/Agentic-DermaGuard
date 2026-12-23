"""Local browser acceptance review; contract fixtures only exist in this test."""
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

FRONT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv("VISUAL_UI_ARTIFACTS", FRONT / "tests/.verify-visual-ui"))
RESULTS = json.loads((FRONT.parent / "backend/examples/responses.json").read_text())
OLD, NEW = "39eea1c2-c2c5-4ada-948e-c7be90a3b9b5", "02845ed0-e0f2-43bd-abd1-41c0e026db53"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def review():
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(FRONT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.set_default_timeout(8000)
        console, errors, posts, streams = [], [], [], []
        page.on("console", lambda m: console.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        decisions = ["RE_IMAGE", "INVALID_INPUT", "REFER"]
        source = OUT / "synthetic-source.png"
        status = {"history": "empty", "ready": False, "auth": False}
        records = [dict(screening_id=i, created_at=f"2026-01-0{n}T12:00:00Z",
                        status="completed", decision="REFER", lesion_id="fixture-group")
                   for i, n in [(NEW, 2), (OLD, 1)]]

        def route(r):
            req = r.request
            path = urlsplit(req.url).path
            def reply(data, code=200):
                r.fulfill(status=code, json=data)
            if path == "/predict":
                assert "authorization" not in req.headers
                posts.append(req.post_data_buffer)
                reply(RESULTS[decisions.pop(0)] if decisions else {}, 200 if len(posts)<=3 else 503)
            elif path.endswith("/login"):
                status["auth"] = True
                reply(dict(access_token="test-only", refresh_token="test-only-refresh", expires_in=3600))
            elif path.endswith("/register"):
                reply({"confirmation_required": True})
            elif path.endswith("/logout"):
                assert req.headers["authorization"] == "Bearer test-only"
                r.fulfill(status=204)
            elif path.endswith("/screenings") and req.method == "POST":
                assert req.headers["authorization"] == "Bearer test-only"
                posts.append(req.post_data_buffer)
                reply(dict(screening_id=NEW, status="queued"), 202)
            elif path.endswith("/screenings"):
                reply({"items": records if status["history"] == "full" else [], "next_cursor": None})
            elif path.endswith("/events"):
                assert req.headers["authorization"] == "Bearer test-only"
                after = req.headers["last-event-id"]
                streams.append(after)
                seq = 1 if after == "0" else 2
                event=dict(type="stage", stage="A1", status="running" if seq==1 else "warning",
                           sequence=seq, screening_id=NEW, message="Image quality update")
                r.fulfill(content_type="text/event-stream", body="data: "+json.dumps(event)+"\n\n")
            elif path.endswith("/compare"):
                assert req.post_data_json["baseline_screening_id"] == OLD
                reply({"comparison":dict(same_owner=True, interval_days=1, prediction_changed=False,
                       confidence_delta=0, baseline=records[1], current=records[0],
                       lesion={"available":False,"note":"Registration unavailable."})})
            elif path.endswith("/visuals"):
                assets=[dict(kind=k, width=240,height=160,url=path+"/"+k) for k in
                        ["quality_overlay","segmentation_mask","gradcam_heatmap"]]
                reply(dict(screening_id=NEW, assets=assets))
            elif "/visuals/" in path or path.endswith("/image"):
                name={"quality_overlay":"quality-overlay","segmentation_mask":"segmentation-mask",
                      "gradcam_heatmap":"quality-overlay"}.get(path.split("/")[-1],"synthetic-source")
                r.fulfill(content_type="image/png",body=(OUT/(name+".png")).read_bytes())
            elif path.endswith("/report.pdf"):
                r.fulfill(content_type="application/pdf",body=b"%PDF-1.4\n%%EOF")
            elif req.method=="DELETE":
                records.remove(next(s for s in records if path.endswith(s["screening_id"])))
                r.fulfill(status=204)
            elif path.endswith(NEW):
                reply(dict(screening={"status":"completed" if status["ready"] else "processing"},
                           result=RESULTS["REFER"] if status["ready"] else None))
            else:
                reply({},404)
        page.route("**/api/v2/**",route)
        page.route("**/predict",route)
        page.goto(url)
        expect(page.get_by_role("navigation").get_by_role("link")).to_have_count(4)
        page.evaluate("document.fonts.ready")
        page.screenshot(path=OUT/"desktop-home.png",full_page=True)
        page.keyboard.press("Tab")
        expect(page.locator(".skip")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("main")).to_be_focused()
        def nav(name):
            page.get_by_role("navigation").get_by_role("link",name=name,exact=True).click()
        nav("New Screening")
        page.screenshot(path=OUT/"desktop-workspace.png",full_page=True)
        btn=page.get_by_role("button",name="Start Analysis")
        btn.click()
        expect(page.locator("#error")).to_contain_text("Choose an image")
        page.locator("#file").set_input_files(source)
        expect(page.locator("#preview")).to_be_visible()
        page.locator("#remove").click()
        expect(page.locator("#preview")).to_be_hidden()
        for i, label in enumerate(["New image needed","Input rejected","Refer for review","could not"]):
            if i:
                nav("Home")
                nav("New Screening")
            page.locator("#file").set_input_files(source)
            expect(page.locator("#preview")).to_be_visible()
            page.get_by_label("Age (years)").fill("48")
            page.get_by_label("Sex",exact=True).select_option("female")
            page.get_by_label("Lesion location").fill("Forearm")
            btn.click()
            if i==3:
                expect(page.locator("#error")).to_contain_text("unavailable")
            else:
                expect(page.locator("main")).to_contain_text(label)
                expect(page.locator("#visStatus")).to_contain_text("Unavailable")
        assert all(s in posts[0] for s in (b'name="age"', b'48', b'female', b'Forearm'))
        assert b'retain_images' not in posts[0]
        nav("History")
        expect(page.locator("#historyStatus")).to_contain_text("No saved screenings")
        nav("Profile")
        page.locator("#switch").click()
        page.get_by_label("Email").fill("test@example.invalid")
        page.get_by_label("Password").fill("fixture")
        page.get_by_role("button",name="Create account").click()
        expect(page.locator("#identity")).to_contain_text("Check your email")
        page.get_by_label("Email").fill("test@example.invalid")
        page.get_by_label("Password").fill("fixture")
        page.get_by_role("button",name="Log in").click()
        expect(page.locator("#identity")).to_contain_text("test@example.invalid")
        nav("New Screening")
        page.locator("#file").set_input_files(source)
        expect(page.locator("#preview")).to_be_visible()
        page.locator("#consent").check()
        page.locator("#retain").check()
        btn.click()
        expect(btn).to_be_disabled()
        expect(page.locator("#stage1")).to_have_text("warning")
        assert streams[:2]==["0","1"] and b'retain_images' in posts[-1] and b'true' in posts[-1]
        status["ready"]=True
        expect(page.locator("#visStatus")).to_contain_text("Source-aligned")
        page.locator("#mode").select_option("blend")
        page.get_by_label("Lesion boundary").check()
        page.get_by_label("Quality defects").check()
        page.locator("#opacity").fill("40")
        page.locator("#zoom").fill("180")
        surface=page.locator(".surface")
        assert surface.evaluate("(s)=>s.style.width")== "180%"
        assert surface.locator("canvas").evaluate("(c)=>c.style.opacity")== "0.4"
        assert surface.locator("canvas").bounding_box()==surface.locator("img").first.bounding_box()
        page.locator("#reset").click()
        expect(surface.locator("canvas")).to_be_hidden()
        status["history"]="full"
        nav("History")
        checks=page.locator("#records input")
        checks.nth(0).check()
        checks.nth(1).check()
        page.locator("#compare").click()
        expect(page.locator("#slider")).to_be_enabled()
        page.locator("#slider").fill("73")
        assert "27%" in page.locator(".comparison img").last.get_attribute("style")
        expect(page.locator("#comparison")).to_contain_text("Registration unavailable")
        nav("History")
        with page.expect_download():
            page.get_by_role("button",name="Download report").first.click()
        page.once("dialog",lambda d:d.dismiss())
        page.get_by_role("button",name="Delete").first.click()
        expect(page.locator(".historyrow")).to_have_count(2)
        page.once("dialog",lambda d:d.accept())
        page.get_by_role("button",name="Delete").first.click()
        expect(page.locator(".historyrow")).to_have_count(1)
        nav("Profile")
        page.get_by_role("button",name="Log out").click()
        expect(page.get_by_role("button",name="Log in")).to_be_visible()
        page.set_viewport_size({"width":390,"height":844})
        for name in ["Home","New Screening","History","Profile"]:
            nav(name)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if name in ("Home","New Screening"):
                page.screenshot(path=OUT/("mobile-home.png" if name=="Home" else "mobile-workspace.png"),full_page=True)
        assert not errors, errors
        assert all("503" in line for line in console), console
        browser.close()
    server.shutdown()
    print("Browser acceptance passed; no uncaught errors. Expected HTTP 503 exercised.")


if __name__=="__main__":
    review()

