"""Mount create_router(...) on the integration app. Legacy routes are untouched."""

import asyncio
import base64
import io
import json
import os
import re
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, Header, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.routing import APIRoute
from PIL import Image
from pydantic import BaseModel, Field, SecretStr
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException

from backend.auth.supabase import SupabaseAuth
from backend.config import settings
from backend.history.errors import Problem
from backend.history.findings import compare, recommendation, summary
from backend.history.processing import Processor, VISUALS
from backend.history.report import render
from backend.storage.private import PrivateStore


def token(request):
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not value or " " in value:
        raise Problem(401, "AUTH_REQUIRED", "A valid bearer session is required.")
    return value


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=1024)


class Refresh(BaseModel):
    refresh_token: SecretStr = Field(min_length=1, max_length=8192)


class Pair(BaseModel):
    baseline_screening_id: UUID


def decode_cursor(cursor):
    try:
        created, key = json.loads(base64.urlsafe_b64decode(cursor).decode())
        return str(created), str(UUID(key))
    except (TypeError, ValueError, UnicodeError) as exc:
        raise Problem(422, "INVALID_CURSOR", "Invalid pagination cursor.") from exc


def inspect_image(content):
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > 2_100_000:
                raise Problem(413, "IMAGE_LIMIT", "Image exceeds the pixel limit.")
            if image.format not in ("PNG", "JPEG"):
                raise Problem(415, "IMAGE_TYPE", "Upload a JPEG or PNG image.")
            media, dimensions = Image.MIME[image.format], image.size
            image.verify()
        # Ensure pixels are decodable before retaining the original for reports.
        with Image.open(io.BytesIO(content)) as image:
            image.load()
        return media, dimensions
    except Image.DecompressionBombError:
        raise Problem(413, "IMAGE_LIMIT", "Image exceeds the pixel limit.") from None
    except (OSError, ValueError, SyntaxError):
        return None, None  # A0 owns the rejection decision.


async def handle_limited(handler, request, limit):
    """Bound chunked bodies as well as declared lengths before multipart spooling."""
    length = request.headers.get("content-length")
    if length and (not length.isdecimal() or len(length) > 18 or int(length) > limit):
        raise Problem(413, "BODY_LIMIT", "Request exceeds the size limit.")
    received = 0

    async def receive():
        nonlocal received
        message = await request.receive()
        received += len(message.get("body", b""))
        if received > limit:
            # Starlette closes partial temporary uploads on this exception.
            raise MultiPartException("Request exceeds the size limit.")
        return message

    try:
        return await handler(Request(request.scope, receive))
    except Exception:
        if received > limit:
            raise Problem(
                413, "BODY_LIMIT", "Request exceeds the size limit."
            ) from None
        raise


def create_router(auth, store, model_version, visuals=None, comparison=None):
    worker = Processor(store, model_version, visuals)

    class PrivateRoute(APIRoute):
        def get_route_handler(self):
            handler = super().get_route_handler()
            protected = self.endpoint.__name__ not in {"login", "register", "refresh"}

            async def handle(request):
                try:
                    if protected:
                        request.state.owner = await auth.identity(token(request))
                    if request.method == "POST":
                        limit = (
                            settings.max_image_bytes + 65536
                            if self.endpoint.__name__ == "create"
                            else 32768
                        )
                        response = await handle_limited(handler, request, limit)
                    else:
                        response = await handler(request)
                except Exception as exc:
                    status, code, message = (
                        500,
                        "PROCESSING_ERROR",
                        "The request could not be completed.",
                    )
                    if isinstance(exc, Problem):
                        status, code, message = exc.status, exc.code, str(exc)
                    elif isinstance(exc, (RequestValidationError, HTTPException)):
                        status = getattr(exc, "status_code", 422)
                        code, message = "INVALID_REQUEST", "Invalid request parameters."
                    response = JSONResponse(
                        {
                            "error": dict(
                                code=code, message=message, request_id=str(uuid4())
                            )
                        },
                        status,
                    )
                    if status == 401:
                        response.headers["WWW-Authenticate"] = "Bearer"
                response.headers["Cache-Control"] = "no-store"
                response.headers["X-Content-Type-Options"] = "nosniff"
                return response

            return handle

    router = APIRouter(
        prefix="/api/v2", route_class=PrivateRoute, on_shutdown=[worker.pool.shutdown]
    )

    @router.post("/auth/register")
    async def register(body: Credentials):
        return await auth.session(
            "signup", dict(email=body.email, password=body.password.get_secret_value())
        )

    @router.post("/auth/login")
    async def login(body: Credentials):
        return await auth.session(
            "token?grant_type=password",
            dict(email=body.email, password=body.password.get_secret_value()),
        )

    @router.post("/auth/refresh")
    async def refresh(body: Refresh):
        return await auth.session(
            "token?grant_type=refresh_token",
            dict(refresh_token=body.refresh_token.get_secret_value()),
        )

    @router.post("/auth/logout", status_code=204)
    async def logout(request: Request):
        await auth.call("logout?scope=local", bearer=token(request))
        return Response(status_code=204)

    @router.post("/screenings", status_code=202)
    async def create(
        request: Request,
        image: UploadFile = File(...),
        image_id: str = Form(None),
        age: int = Form(None, ge=0, le=120),
        sex: str = Form(None),
        lesion_location: str = Form(None),
        lesion_id: UUID = Form(None),
        retain_images: bool = Form(False),
    ):
        filename = Path(image.filename or "")
        if filename.suffix.lower() not in (
            ".jpg",
            ".jpeg",
            ".png",
        ) or image.content_type not in (
            "image/png",
            "image/jpeg",
            "application/octet-stream",
        ):
            raise Problem(415, "IMAGE_TYPE", "Upload a JPEG or PNG image.")
        content = await image.read(settings.max_image_bytes + 1)
        if not content:
            raise Problem(400, "EMPTY_IMAGE", "The image is empty.")
        if len(content) > settings.max_image_bytes:
            raise Problem(413, "IMAGE_LIMIT", "Image exceeds the size limit.")
        name = image_id or filename.stem
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", name):
            raise Problem(422, "INVALID_ID", "Invalid image identifier.")
        media, dimensions = await run_in_threadpool(inspect_image, content)
        context = dict(image_id=name, age=age, sex=sex, lesion_location=lesion_location)
        sid, created = await run_in_threadpool(
            worker.submit,
            request.state.owner,
            str(lesion_id) if lesion_id else None,
            context,
            retain_images,
            content,
            media,
            dimensions,
        )
        url = f"/api/v2/screenings/{sid}"
        return dict(
            screening_id=sid,
            status="queued",
            created_at=created,
            events_url=url + "/events",
            result_url=url,
        )

    @router.get("/screenings")
    def history(
        request: Request,
        limit: int = Query(20, ge=1, le=100),
        cursor: str = Query(None, max_length=400),
        lesion_id: UUID = None,
    ):
        where = ["owner=?"]
        values = [request.state.owner]
        if lesion_id:
            where.append("lesion_id=?")
            values.append(str(lesion_id))
        if cursor:
            where.append("(created,id)<(?,?)")
            values.extend(decode_cursor(cursor))
        with store.transaction() as db:
            rows = db.execute(
                "select * from screenings where "
                + " and ".join(where)
                + " order by created desc,id desc limit ?",
                (*values, limit + 1),
            ).fetchall()
        items = [summary(row) for row in rows[:limit]]
        following = None
        if len(rows) > limit:
            anchor = rows[limit - 1]
            following = base64.urlsafe_b64encode(
                json.dumps([anchor["created"], anchor["id"]]).encode()
            ).decode()
        return dict(items=items, next_cursor=following)

    @router.get("/screenings/{sid}")
    def detail(request: Request, sid: UUID):
        with store.transaction() as db:
            row = store.owned(db, request.state.owner, str(sid))
            result = json.loads(row["result"] or "null")
            item = summary(row)
            if row["status"] in ("failed", "completed"):
                item["recommendation"] = recommendation(result)
            return dict(screening=item, result=result)

    @router.delete("/screenings/{sid}", status_code=204)
    def delete(request: Request, sid: UUID):
        store.delete(request.state.owner, str(sid))
        return Response(status_code=204)

    @router.get("/screenings/{sid}/visuals")
    def listing(request: Request, sid: UUID):
        with store.transaction() as db:
            row = store.owned(db, request.state.owner, str(sid))
            capabilities = dict.fromkeys(
                VISUALS,
                (
                    "pending"
                    if row["status"] in ("queued", "processing")
                    else "unavailable"
                ),
            )
            capabilities.update(json.loads(row["capabilities"]))
            assets = [
                dict(
                    **json.loads(a["metadata"]),
                    kind=a["kind"],
                    media_type=a["media"],
                    url=f"/api/v2/screenings/{sid}/visuals/{a['kind']}",
                )
                for a in db.execute(
                    "select kind,media,metadata from assets where screening=? and kind!='image'",
                    (str(sid),),
                )
            ]
        return dict(screening_id=sid, assets=assets, capabilities=capabilities)

    def binary(owner, sid, kind):
        with store.transaction() as db:
            asset = store.read_asset(db, owner, str(sid), kind)
            return Response(asset["content"], media_type=asset["media"])

    @router.get("/screenings/{sid}/image")
    def original(request: Request, sid: UUID):
        return binary(request.state.owner, sid, "image")

    @router.get("/screenings/{sid}/visuals/{kind}")
    def visual(request: Request, sid: UUID, kind: str):
        if kind not in VISUALS:
            from backend.history.errors import missing

            raise missing()
        return binary(request.state.owner, sid, kind)

    @router.post("/screenings/{sid}/compare")
    def pair(request: Request, sid: UUID, body: Pair):
        with store.transaction() as db:
            return compare(
                store,
                db,
                request.state.owner,
                str(sid),
                str(body.baseline_screening_id),
                comparison,
            )

    @router.get("/screenings/{sid}/report.pdf")
    def report(request: Request, sid: UUID, baseline_screening_id: UUID = None):
        with store.transaction() as db:
            db.execute("begin")
            row = store.owned(db, request.state.owner, str(sid))
            if row["status"] != "completed":
                raise Problem(
                    409, "REPORT_UNAVAILABLE", "A completed screening is required."
                )
            compared = None
            if baseline_screening_id:
                compared = compare(
                    store,
                    db,
                    request.state.owner,
                    str(sid),
                    str(baseline_screening_id),
                    comparison,
                )["comparison"]
            assets = db.execute(
                "select * from assets where screening=? order by kind!='image',kind",
                (str(sid),),
            ).fetchall()
        try:
            data = render(row, json.loads(row["result"]), assets, compared)
        except ImportError:
            raise Problem(
                503, "REPORT_UNAVAILABLE", "The report renderer is unavailable."
            ) from None
        return Response(
            data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="screening-{sid}.pdf"'
            },
        )

    @router.get("/screenings/{sid}/events")
    async def events(
        request: Request,
        sid: UUID,
        last: int = Header(0, alias="Last-Event-ID", ge=0, le=2**63 - 1),
    ):
        owner = request.state.owner

        def read(after):
            with store.transaction() as db:
                db.execute("begin")
                row = store.owned(db, owner, str(sid))
                payloads = db.execute(
                    "select sequence,payload from events where screening=? and sequence>? order by sequence",
                    (str(sid), after),
                ).fetchall()
                return payloads, row["status"] in ("completed", "failed")

        first = await run_in_threadpool(read, last)

        async def stream():
            after = last
            batch, done = first
            while True:
                for event in batch:
                    after = event["sequence"]
                    yield f"id: {after}\ndata: {event['payload']}\n\n"
                if done or await request.is_disconnected():
                    return
                yield ": keep-alive\n\n"
                await asyncio.sleep(1)
                try:
                    if await auth.identity(token(request)) != owner:
                        return
                    batch, done = await run_in_threadpool(read, after)
                except Exception:
                    return

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},
        )

    return router


def configured_router(**providers):
    from backend.history.providers import gradcam, member_comparison

    visuals = {"gradcam_heatmap": gradcam, **providers.pop("visuals", {})}
    providers.setdefault("comparison", member_comparison)
    if os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_PUBLISHABLE_KEY"):
        auth = SupabaseAuth(
            os.environ["SUPABASE_URL"], os.environ["SUPABASE_PUBLISHABLE_KEY"]
        )
    elif os.getenv("DATABASE_URL"):
        from backend.auth.neon import NeonAuth

        auth = NeonAuth(os.environ["DATABASE_URL"])
    else:
        raise KeyError("Configure SUPABASE_URL/SUPABASE_PUBLISHABLE_KEY or DATABASE_URL.")
    version = os.environ["DERMAGUARD_MODEL_VERSION"].strip()
    if not version:
        raise ValueError("A verified model version is required.")
    return create_router(
        auth,
        PrivateStore(os.environ["DERMAGUARD_HISTORY_DB"]),
        version,
        visuals=visuals,
        **providers,
    )
