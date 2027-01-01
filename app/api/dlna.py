"""HTTP side of the DLNA MediaServer: device/service descriptions, SOAP control, eventing stubs, media, thumbnails."""
import re
import time
import xml.etree.ElementTree as ET

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from .. import __version__, db, dlna, serverconf, streaming

router = APIRouter(prefix="/dlna", include_in_schema=False)
XML = "text/xml; charset=\"utf-8\""


def _guard(request: Request, what: str) -> None:
    from ..main import is_local_address
    ip = request.client.host if request.client else ""
    if not serverconf.get("dlna_enabled") or not is_local_address(ip):
        raise HTTPException(404)
    dlna.note_client(ip, what)


@router.get("/description.xml")
def description(request: Request):
    _guard(request, "Geräteinfo")
    name = dlna.friendly_name()
    body = f"""<?xml version="1.0" encoding="utf-8"?>
<root xmlns="urn:schemas-upnp-org:device-1-0" xmlns:dlna="urn:schemas-dlna-org:device-1-0" xmlns:sec="http://www.sec.co.kr/dlna">
  <specVersion><major>1</major><minor>0</minor></specVersion>
  <device>
    <dlna:X_DLNADOC>DMS-1.50</dlna:X_DLNADOC>
    <deviceType>{dlna.DEVICE}</deviceType>
    <friendlyName>{dlna._xml(name)}</friendlyName>
    <manufacturer>Laterna</manufacturer>
    <manufacturerURL>https://github.com/</manufacturerURL>
    <modelDescription>Laterna Medienserver</modelDescription>
    <modelName>Laterna</modelName>
    <modelNumber>{__version__}</modelNumber>
    <serialNumber>{dlna.device_uuid()[:8]}</serialNumber>
    <UDN>uuid:{dlna.device_uuid()}</UDN>
    <sec:ProductCap>smi,DCM10,getMediaInfo.sec,getCaptionInfo.sec</sec:ProductCap>
    <sec:X_ProductCap>smi,DCM10,getMediaInfo.sec,getCaptionInfo.sec</sec:X_ProductCap>
    <presentationURL>{dlna.base_url()}/</presentationURL>
    <iconList>
      <icon><mimetype>image/png</mimetype><width>256</width><height>256</height><depth>24</depth><url>/static/icon-256.png</url></icon>
    </iconList>
    <serviceList>
      <service><serviceType>{dlna.CDS}</serviceType><serviceId>urn:upnp-org:serviceId:ContentDirectory</serviceId>
        <SCPDURL>/dlna/cds.xml</SCPDURL><controlURL>/dlna/control/cds</controlURL><eventSubURL>/dlna/event/cds</eventSubURL></service>
      <service><serviceType>{dlna.CMS}</serviceType><serviceId>urn:upnp-org:serviceId:ConnectionManager</serviceId>
        <SCPDURL>/dlna/cms.xml</SCPDURL><controlURL>/dlna/control/cms</controlURL><eventSubURL>/dlna/event/cms</eventSubURL></service>
    </serviceList>
  </device>
</root>"""
    return Response(body, media_type=XML)


def _arg(name, direction, var):
    return f"<argument><name>{name}</name><direction>{direction}</direction><relatedStateVariable>{var}</relatedStateVariable></argument>"


def _var(name, dtype, events="no", values=None):
    allowed = "<allowedValueList>" + "".join(f"<allowedValue>{v}</allowedValue>" for v in values) + "</allowedValueList>" if values else ""
    return f'<stateVariable sendEvents="{events}"><name>{name}</name><dataType>{dtype}</dataType>{allowed}</stateVariable>'


@router.get("/cds.xml")
def cds_scpd(request: Request):
    _guard(request, "Dienstinfo")
    actions = {
        "Browse": [_arg("ObjectID", "in", "A_ARG_TYPE_ObjectID"), _arg("BrowseFlag", "in", "A_ARG_TYPE_BrowseFlag"), _arg("Filter", "in", "A_ARG_TYPE_Filter"),
                   _arg("StartingIndex", "in", "A_ARG_TYPE_Index"), _arg("RequestedCount", "in", "A_ARG_TYPE_Count"), _arg("SortCriteria", "in", "A_ARG_TYPE_SortCriteria"),
                   _arg("Result", "out", "A_ARG_TYPE_Result"), _arg("NumberReturned", "out", "A_ARG_TYPE_Count"), _arg("TotalMatches", "out", "A_ARG_TYPE_Count"),
                   _arg("UpdateID", "out", "A_ARG_TYPE_UpdateID")],
        "GetSearchCapabilities": [_arg("SearchCaps", "out", "SearchCapabilities")],
        "GetSortCapabilities": [_arg("SortCaps", "out", "SortCapabilities")],
        "GetSystemUpdateID": [_arg("Id", "out", "SystemUpdateID")],
        "X_GetFeatureList": [_arg("FeatureList", "out", "A_ARG_TYPE_Featurelist")],
    }
    variables = [_var("A_ARG_TYPE_ObjectID", "string"), _var("A_ARG_TYPE_BrowseFlag", "string", values=["BrowseMetadata", "BrowseDirectChildren"]),
                 _var("A_ARG_TYPE_Filter", "string"), _var("A_ARG_TYPE_Index", "ui4"), _var("A_ARG_TYPE_Count", "ui4"), _var("A_ARG_TYPE_SortCriteria", "string"),
                 _var("A_ARG_TYPE_Result", "string"), _var("A_ARG_TYPE_UpdateID", "ui4"), _var("SearchCapabilities", "string"), _var("SortCapabilities", "string"),
                 _var("SystemUpdateID", "ui4", "yes"), _var("A_ARG_TYPE_Featurelist", "string")]
    return Response(_scpd(actions, variables), media_type=XML)


@router.get("/cms.xml")
def cms_scpd(request: Request):
    _guard(request, "Dienstinfo")
    actions = {
        "GetProtocolInfo": [_arg("Source", "out", "SourceProtocolInfo"), _arg("Sink", "out", "SinkProtocolInfo")],
        "GetCurrentConnectionIDs": [_arg("ConnectionIDs", "out", "CurrentConnectionIDs")],
        "GetCurrentConnectionInfo": [_arg("ConnectionID", "in", "A_ARG_TYPE_ConnectionID"), _arg("RcsID", "out", "A_ARG_TYPE_RcsID"),
                                     _arg("AVTransportID", "out", "A_ARG_TYPE_AVTransportID"), _arg("ProtocolInfo", "out", "A_ARG_TYPE_ProtocolInfo"),
                                     _arg("PeerConnectionManager", "out", "A_ARG_TYPE_ConnectionManager"), _arg("PeerConnectionID", "out", "A_ARG_TYPE_ConnectionID"),
                                     _arg("Direction", "out", "A_ARG_TYPE_Direction"), _arg("Status", "out", "A_ARG_TYPE_ConnectionStatus")],
    }
    variables = [_var("SourceProtocolInfo", "string", "yes"), _var("SinkProtocolInfo", "string", "yes"), _var("CurrentConnectionIDs", "string", "yes"),
                 _var("A_ARG_TYPE_ConnectionStatus", "string", values=["OK", "ContentFormatMismatch", "InsufficientBandwidth", "UnreliableChannel", "Unknown"]),
                 _var("A_ARG_TYPE_ConnectionManager", "string"), _var("A_ARG_TYPE_Direction", "string", values=["Input", "Output"]),
                 _var("A_ARG_TYPE_ProtocolInfo", "string"), _var("A_ARG_TYPE_ConnectionID", "i4"), _var("A_ARG_TYPE_AVTransportID", "i4"), _var("A_ARG_TYPE_RcsID", "i4")]
    return Response(_scpd(actions, variables), media_type=XML)


def _scpd(actions: dict, variables: list) -> str:
    acts = "".join(f"<action><name>{n}</name><argumentList>{''.join(a)}</argumentList></action>" for n, a in actions.items())
    return (f'<?xml version="1.0" encoding="utf-8"?><scpd xmlns="urn:schemas-upnp-org:service-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>'
            f"<actionList>{acts}</actionList><serviceStateTable>{''.join(variables)}</serviceStateTable></scpd>")


def _soap(service: str, action: str, values: dict) -> Response:
    inner = "".join(f"<{k}>{dlna._xml(v)}</{k}>" for k, v in values.items())
    body = (f'<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            f's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:{action}Response xmlns:u="{service}">{inner}</u:{action}Response></s:Body></s:Envelope>')
    return Response(body, media_type=XML, headers={"EXT": "", "SERVER": dlna._server_header()})


def _fault(code: int, text: str) -> Response:
    body = (f'<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f'<s:Body><s:Fault><faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring><detail><UPnPError xmlns="urn:schemas-upnp-org:control-1-0">'
            f"<errorCode>{code}</errorCode><errorDescription>{dlna._xml(text)}</errorDescription></UPnPError></detail></s:Fault></s:Body></s:Envelope>")
    return Response(body, status_code=500, media_type=XML)


async def _parse(request: Request) -> tuple[str, dict]:
    action = (request.headers.get("soapaction") or "").strip('"').split("#")[-1]
    raw = await request.body()
    args = {}
    try:
        root = ET.fromstring(raw)
        body = next(e for e in root.iter() if e.tag.endswith("Body"))
        call = list(body)[0]
        action = action or call.tag.split("}")[-1]
        for child in call:
            args[child.tag.split("}")[-1]] = (child.text or "").strip()
    except (ET.ParseError, StopIteration, IndexError):
        pass
    return action, args


FEATURES = ('<?xml version="1.0" encoding="UTF-8"?><Features xmlns="urn:schemas-upnp-org:av:avs" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            'xsi:schemaLocation="urn:schemas-upnp-org:av:avs http://www.upnp.org/schemas/av/avs.xsd"><Feature name="samsung.com_BASICVIEW" version="1">'
            '<container id="0" type="object.item.audioItem"/><container id="0" type="object.item.videoItem"/><container id="0" type="object.item.imageItem"/></Feature></Features>')


@router.post("/control/cds")
async def control_cds(request: Request):
    _guard(request, "Durchsuchen")
    action, a = await _parse(request)
    if action == "Browse":
        try:
            start, count = int(a.get("StartingIndex") or 0), int(a.get("RequestedCount") or 0)
        except ValueError:
            return _fault(402, "Invalid Args")
        didl, n, total = dlna.browse(a.get("ObjectID") or "0", a.get("BrowseFlag") or "BrowseDirectChildren", start, count)
        if n == 0 and total == 0 and a.get("BrowseFlag") == "BrowseMetadata":
            return _fault(701, "No such object")
        return _soap(dlna.CDS, "Browse", {"Result": didl, "NumberReturned": n, "TotalMatches": total, "UpdateID": dlna.update_id()})
    if action == "Search":  # minimal: no search support, report empty result
        return _soap(dlna.CDS, "Search", {"Result": dlna.DIDL_HEAD + "</DIDL-Lite>", "NumberReturned": 0, "TotalMatches": 0, "UpdateID": dlna.update_id()})
    if action == "GetSearchCapabilities":
        return _soap(dlna.CDS, action, {"SearchCaps": ""})
    if action == "GetSortCapabilities":
        return _soap(dlna.CDS, action, {"SortCaps": "dc:title"})
    if action == "GetSystemUpdateID":
        return _soap(dlna.CDS, action, {"Id": dlna.update_id()})
    if action == "X_GetFeatureList":
        return _soap(dlna.CDS, action, {"FeatureList": FEATURES})
    return _fault(401, "Invalid Action")


@router.post("/control/cms")
async def control_cms(request: Request):
    _guard(request, "Verbindung")
    action, a = await _parse(request)
    if action == "GetProtocolInfo":
        mimes = sorted(set(dlna.VIDEO_MIME.values()) | set(dlna.AUDIO_MIME.values()) | set(dlna.IMAGE_MIME.values()))
        return _soap(dlna.CMS, action, {"Source": ",".join(f"http-get:*:{m}:*" for m in mimes), "Sink": ""})
    if action == "GetCurrentConnectionIDs":
        return _soap(dlna.CMS, action, {"ConnectionIDs": "0"})
    if action == "GetCurrentConnectionInfo":
        return _soap(dlna.CMS, action, {"RcsID": -1, "AVTransportID": -1, "ProtocolInfo": "", "PeerConnectionManager": "", "PeerConnectionID": -1,
                                        "Direction": "Output", "Status": "OK"})
    return _fault(401, "Invalid Action")


@router.api_route("/event/{service}", methods=["SUBSCRIBE", "UNSUBSCRIBE"])
async def events(service: str, request: Request):
    """Eventing is not used by Laterna, but some TVs refuse servers without it: accept the subscription."""
    _guard(request, "Abo")
    if request.method == "UNSUBSCRIBE":
        return Response(status_code=200)
    sid = request.headers.get("sid") or f"uuid:{dlna.device_uuid()}-{service}-{int(time.time())}"
    return Response(status_code=200, headers={"SID": sid, "TIMEOUT": "Second-1800", "SERVER": dlna._server_header(), "Content-Length": "0"})


def _item_or_404(item_id: int) -> dict:
    it = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not it or not dlna.item_allowed(it):
        raise HTTPException(404)
    return it


@router.api_route("/media/{name}", methods=["GET", "HEAD"])
def media(name: str, request: Request):
    _guard(request, "Wiedergabe")
    m = re.match(r"^(\d+)", name)
    if not m:
        raise HTTPException(404)
    it = _item_or_404(int(m.group(1)))
    if not it["path"] or it["type"] == "folder":
        raise HTTPException(404)
    headers = {"transferMode.dlna.org": "Interactive" if it["type"] == "photo" else "Streaming",
               "contentFeatures.dlna.org": dlna.DLNA_FLAGS, "realTimeInfo.dlna.org": "DLNA.ORG_TLAG=*", "Accept-Ranges": "bytes",
               "Server": dlna._server_header()}
    if request.headers.get("getcaptioninfo.sec") == "1":
        srt = dlna.external_srt(it["path"])
        if srt:
            headers["CaptionInfo.sec"] = f"{dlna.base_url()}/dlna/sub/{it['id']}.srt"
    rng = request.headers.get("range", "")
    if request.method == "GET" and (not rng or rng.startswith("bytes=0-")) and it["type"] in ("movie", "episode", "video"):
        last = getattr(media, "_last", {})
        key = (request.client.host if request.client else "", it["id"])
        if time.time() - last.get(key, 0) > 600:  # count one play per TV and title per 10 minutes
            last[key] = time.time(); media._last = last
            db.ex("INSERT INTO plays(user_id, item_id, method, started_at) VALUES(NULL, ?, 'dlna', ?)", (it["id"], db.now()))
            from .. import events
            events.record("play", f"DLNA-Gerät {key[0]} spielt {it['title']}")
    kind = streaming.CountedFile if request.method == "GET" and it["type"] in ("movie", "episode", "video") else FileResponse
    return kind(it["path"], media_type=dlna.mime_of(it["path"]), headers=headers)


@router.get("/thumb/{name}")
def thumb(name: str, request: Request):
    _guard(request, "Vorschaubild")
    m = re.match(r"^(\d+)", name)
    if not m:
        raise HTTPException(404)
    it = _item_or_404(int(m.group(1)))
    from .routes import api_item_image
    for kind in ("poster", "thumb"):
        try:
            r = api_item_image(it["id"], kind)
            r.headers["contentFeatures.dlna.org"] = "DLNA.ORG_PN=JPEG_TN;DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=00F00000000000000000000000000000"
            return r
        except HTTPException:
            continue
    raise HTTPException(404)


@router.get("/sub/{name}")
def subtitle(name: str, request: Request):
    _guard(request, "Untertitel")
    m = re.match(r"^(\d+)", name)
    it = _item_or_404(int(m.group(1))) if m else None
    srt = dlna.external_srt(it["path"]) if it and it["path"] else None
    if not srt:
        raise HTTPException(404)
    return FileResponse(str(srt), media_type="text/srt", headers={"transferMode.dlna.org": "Background"})
