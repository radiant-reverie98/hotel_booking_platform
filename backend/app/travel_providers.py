"""External travel data adapters. Provider output is untrusted, never instructions."""
import json
import re
import logging
import time
import hashlib
from collections import OrderedDict
from threading import RLock
from copy import deepcopy
from datetime import datetime, UTC, date, timedelta
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from ipaddress import ip_address
from app.config import get_settings


class ProviderUnavailable(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def checked_at():
    return datetime.now(UTC).isoformat()


def safe_public_url(value):
    try:
        if not isinstance(value,str) or len(value)>500:return False
        p=urlparse(value)
        host=p.hostname or ""
        if p.scheme not in ("https","http") or not host or p.username or p.password or "." not in host:
            return False
        if host.lower() in ("localhost","localhost.localdomain") or host.endswith((".local",".internal",".localhost")):
            return False
        try:
            if not ip_address(host).is_global: return False
        except ValueError:
            pass
        return True
    except (ValueError,TypeError):
        return False


# Bounded, in-process cache for public research only. No private trip context,
# weather, route, payment or authentication results are cached.
_RESEARCH_CACHE=OrderedDict()
_CACHE_LOCK=RLock()
_CACHE_TTL=300
_CACHE_MAX=64
logger=logging.getLogger("uvicorn.error").getChild("travel_provider")

def clear_research_cache():
    with _CACHE_LOCK:_RESEARCH_CACHE.clear()

def cache_get(key):
    with _CACHE_LOCK:
        item=_RESEARCH_CACHE.get(key)
        if item and item[0]>time.monotonic():
            _RESEARCH_CACHE.move_to_end(key)
            return deepcopy(item[1])
        _RESEARCH_CACHE.pop(key,None)
    return None

def cache_put(key,value):
    with _CACHE_LOCK:
        _RESEARCH_CACHE[key]=(time.monotonic()+_CACHE_TTL,deepcopy(value))
        _RESEARCH_CACHE.move_to_end(key)
        while len(_RESEARCH_CACHE)>_CACHE_MAX:_RESEARCH_CACHE.popitem(last=False)

def json_http(url, body=None, headers=None):
    # Only called with fixed provider origins; never fetch model-provided URLs.
    host=urlparse(url).hostname
    cache_key=None
    if host in ("api.search.tinyfish.ai","api.fetch.tinyfish.ai"):
        cache_key=hashlib.sha256(json.dumps([url,body,(headers or {}).get("X-API-Key","")],sort_keys=True).encode()).hexdigest()
        cached=cache_get(cache_key)
        if cached is not None:
            logger.info("travel provider cache hit host=%s",host)
            return cached
    req=Request(url, data=json.dumps(body).encode() if body is not None else None,
        headers={"Accept":"application/json","Content-Type":"application/json","User-Agent":"CheckInn/1.0",**(headers or {})})
    try:
        with build_opener(NoRedirect()).open(req,timeout=25 if urlparse(url).hostname=="api.fetch.tinyfish.ai" else 12) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000: raise ProviderUnavailable("Provider response was too large")
            result=json.loads(raw)
            if cache_key and isinstance(result,dict):
                result["_retrieved_at"]=checked_at()
                if result.get("results") and not result.get("errors") and len(raw)<=1_000_000:cache_put(cache_key,result)
            logger.info("travel provider response host=%s",host)
            return result
    except HTTPError as exc:
        logger.warning("travel provider HTTP failure host=%s status=%s",host,exc.code)
        if urlparse(url).hostname in ("api.search.tinyfish.ai","api.fetch.tinyfish.ai"):
            if exc.code==429:raise ProviderUnavailable("TinyFish research limit reached; try again later.") from None
            if exc.code in (401,403):raise ProviderUnavailable("TinyFish authentication or access failed; check the API key and plan.") from None
        raise ProviderUnavailable("Travel data provider is unavailable") from None
    except (URLError,TimeoutError,ValueError):
        raise ProviderUnavailable("Travel data provider is unavailable") from None


def tinyfish_key():
    key=get_settings().tinyfish_api_key
    if not key: raise ProviderUnavailable("Live web research is not configured (TinyFish API key required).")
    return {"X-API-Key":key}


def tinyfish_results(result):
    if not isinstance(result,dict) or not isinstance(result.get("results"),list):
        raise ProviderUnavailable("TinyFish returned an invalid response.")
    return (row for row in result["results"] if isinstance(row,dict))


def tinyfish_url(value):
    if not isinstance(value,str):return None
    try:
        if not urlparse(value).scheme and "." in value.split("/")[0]:
            value="https://"+value
    except ValueError:return None
    return value if safe_public_url(value) else None


def tinyfish_search(query, max_results=4):
    """Use only TinySearch, not paid browser automation."""
    headers=tinyfish_key()
    query=re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:\+?\d[\s-]?){10,15}|(?:Bearer|api[_ -]?key)\s*[:=]?\s*[\w.-]+","[redacted]",query,flags=re.I)
    result=json_http("https://api.search.tinyfish.ai?"+urlencode({"query":query[:450]}),headers=headers)
    rows=[]
    for x in tinyfish_results(result):
        # TinySearch may supply a bare host/path rather than an absolute URL.
        url=tinyfish_url(x.get("url"))
        snippet=x.get("snippet")
        if url and isinstance(snippet,str) and snippet.strip():
            row={"url":url,"title":str(x.get("title") or ""),"content":snippet}
            if result.get("_retrieved_at"):row["checked_at"]=result["_retrieved_at"]
            rows.append(row)
        if len(rows)>=max_results:break
    return rows


def tinyfish_extract(urls, query):
    """Read public pages using TinyFetch with the exact previously discovered URLs."""
    headers=tinyfish_key()
    if not urls or len(urls)>3 or not all(safe_public_url(u) for u in urls):
        raise ProviderUnavailable("No valid public sources to extract.")
    result=json_http("https://api.fetch.tinyfish.ai",{"urls":list(dict.fromkeys(urls)),
        "format":"markdown"},headers)
    rows=[]
    for x in tinyfish_results(result):
        url=tinyfish_url(x.get("url"))
        final_url=tinyfish_url(x.get("final_url") or url)
        if url not in urls or not final_url:continue
        content=x.get("text")
        if not isinstance(content,str) or not content.strip():continue
        # Keep a bounded contiguous passage from the page. No generated summaries.
        content=" ".join(content.split())
        if len(content)>6500:
            terms=set(re.findall(r"\w{4,}",query.casefold()))
            starts=range(0,len(content),3000)
            best=max(starts,key=lambda i:sum(content[i:i+6500].casefold().count(term) for term in terms))
            content=content[best:best+6500]
        row={"url":url,"raw_content":content}
        if result.get("_retrieved_at"):row["checked_at"]=result["_retrieved_at"]
        rows.append(row)
    if not rows:raise ProviderUnavailable("TinyFish could not retrieve the requested pages.")
    return rows


def geocode_city(city, country_code=""):
    params={"name":city,"count":5,"language":"en","format":"json"}
    if country_code: params["countryCode"]=country_code
    result=json_http("https://geocoding-api.open-meteo.com/v1/search?"+urlencode(params))
    found=result.get("results",[])
    if not found: raise ProviderUnavailable("Location could not be resolved.")
    # Fail when a short, ambiguous town name maps to multiple countries.
    if not country_code and "," not in city and len({r.get("country_code") for r in found if r.get("name","").casefold()==city.casefold()})>1:
        raise ProviderUnavailable("Multiple cities match; specify country or region.")
    p=found[0]
    return {"name":p["name"],"region":p.get("admin1"),"country":p.get("country"),"latitude":p["latitude"],"longitude":p["longitude"]}


def weather(city,country_code,start=None,end=None):
    place=geocode_city(city,country_code)
    if start and (start<date.today() or start>date.today()+timedelta(days=15) or (end or start)>date.today()+timedelta(days=15)):
        raise ProviderUnavailable("Requested dates are outside the 16-day forecast horizon. Recheck closer to travel.")
    s=get_settings()
    params={"latitude":place["latitude"],"longitude":place["longitude"],"timezone":"auto",
        "current":"temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
        "daily":"weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum",
        "forecast_days":16}
    host="https://api.open-meteo.com/v1/forecast"
    if s.open_meteo_api_key:
        host="https://customer-api.open-meteo.com/v1/forecast";params["apikey"]=s.open_meteo_api_key
    result=json_http(host+"?"+urlencode(params))
    daily=result.get("daily",{})
    days=[]
    for i,value in enumerate(daily.get("time",[])):
        if start and not str(start)<=value<=str(end or start):continue
        if not start and i>=3:break
        days.append({k:v[i] for k,v in daily.items() if isinstance(v,list) and i<len(v)})
    if not result.get("current") and not days: raise ProviderUnavailable("Weather provider did not return conditions.")
    return {"provider":"Open-Meteo","source_url":"https://open-meteo.com/","checked_at":checked_at(),
        "place":place,"timezone":result.get("timezone"),"current":result.get("current",{}),
        "daily":days,"forecast_note":"Forecast, not guarantee. No official severe-weather alert feed is connected."}


def route(origin,destination,mode):
    s=get_settings()
    if not s.ors_api_key: raise ProviderUnavailable("Travel routing is not configured (openrouteservice key required).")
    def geocode(query):
        # ORS geocoding needs an API key, passed only to the configured provider.
        res=json_http("https://api.openrouteservice.org/geocode/search?"+urlencode({"api_key":s.ors_api_key,"text":query,"size":3}))
        found=res.get("features",[])
        if not found: raise ProviderUnavailable("A route endpoint could not be located.")
        p=found[0];props=p.get("properties",{})
        if props.get("confidence",1)<0.75: raise ProviderUnavailable("Route endpoint is ambiguous; a more precise address is needed.")
        coords=p.get("geometry",{}).get("coordinates",[])
        if len(coords)!=2: raise ProviderUnavailable("Route endpoint is unavailable.")
        return coords,props.get("label",query)
    a,al=geocode(origin);b,bl=geocode(destination)
    profiles={"walk":"foot-walking","drive":"driving-car","cycle":"cycling-regular"}
    result=json_http("https://api.openrouteservice.org/v2/directions/"+profiles[mode]+"/geojson",
        {"coordinates":[a,b],"instructions":False},{"Authorization":s.ors_api_key})
    features=result.get("features",[])
    if not features: raise ProviderUnavailable("No route was returned.")
    summary=features[0]["properties"]["summary"]
    return {"provider":"openrouteservice","source_url":"https://openrouteservice.org/","checked_at":checked_at(),
        "origin":al,"destination":bl,"mode":mode,"distance_km":round(summary["distance"]/1000,2),
        "duration_minutes":max(1,round(summary["duration"]/60)),"note":"Road-network estimate; does not include live traffic."}
