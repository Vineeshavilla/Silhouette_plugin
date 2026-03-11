// MyTest.cpp
// SAM/AI Tool Panel — OpenFX 1.4 ImageEffect Plugin for Boris FX Silhouette
// Matches api_plugin (Silhouette 5.1) workflow: /api/v1/ health, process_sequence,
// status, download_all, tasks. Prompts List JSON updated locally for Create Selection /
// Create Text Prompt / Clear. Generate runs process_sequence, polls status, downloads
// ZIP and extracts. All network calls run on a detached thread.

#include "ofxCore.h"
#include "ofxImageEffect.h"
#include "ofxParam.h"
#include "ofxProperty.h"
#include "ofxMultiThread.h"

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winhttp.h>
#include <shobjidl.h>
#include <processenv.h>
#pragma comment(lib, "winhttp.lib")
#pragma comment(lib, "ole32.lib")

#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <sstream>
#include <thread>
#include <vector>
#include <algorithm>
#include <map>


// ---------------------------------------------------------------------------
// Global host pointer
// ---------------------------------------------------------------------------
static OfxHost *gHost = nullptr;

// ---------------------------------------------------------------------------
// Suite helpers — fetch all three suites at once
// ---------------------------------------------------------------------------
struct Suites {
    const OfxPropertySuiteV1    *prop;
    const OfxImageEffectSuiteV1 *ie;
    const OfxParameterSuiteV1   *params;
};

static Suites fetchSuites()
{
    Suites s;
    s.prop   = (const OfxPropertySuiteV1 *)    gHost->fetchSuite(gHost->host, kOfxPropertySuite,    1);
    s.ie     = (const OfxImageEffectSuiteV1 *)  gHost->fetchSuite(gHost->host, kOfxImageEffectSuite, 1);
    s.params = (const OfxParameterSuiteV1 *)    gHost->fetchSuite(gHost->host, kOfxParameterSuite,   1);
    return s;
}

// ---------------------------------------------------------------------------
// Parameter I/O helpers
// ---------------------------------------------------------------------------
static std::string getStringParam(const OfxParameterSuiteV1 *params,
                                   OfxParamSetHandle pset,
                                   const char *name)
{
    OfxParamHandle h = nullptr;
    params->paramGetHandle(pset, name, &h, nullptr);
    if (!h) return "";
    char *val = nullptr;
    params->paramGetValue(h, &val);
    return (val && val[0]) ? std::string(val) : "";
}

static int getIntParam(const OfxParameterSuiteV1 *params,
                        OfxParamSetHandle pset,
                        const char *name)
{
    OfxParamHandle h = nullptr;
    params->paramGetHandle(pset, name, &h, nullptr);
    if (!h) return 0;
    int val = 0;
    params->paramGetValue(h, &val);
    return val;
}

// Last task ID from most recent Generate (used by Cancel Task; not shown in UI)
static std::string g_lastTaskId;

// Cache of last Prompts List we set (per effect). Used when host does not persist param updates from background thread.
static std::map<OfxImageEffectHandle, std::string> g_promptsListCache;

// Pending Prompts List update (per effect). Background threads store here; applied on main thread in onInstanceChanged
// because many OFX hosts (e.g. Silhouette) do not accept paramSetValue from a worker thread.
static std::map<OfxImageEffectHandle, std::string> g_pendingPromptsListUpdate;

// Cache of latest Status Messages per effect so "Refresh Status" (main thread) can show current progress.
static std::map<OfxImageEffectHandle, std::string> g_statusMessageCache;

// Cache of latest Last Debug Info per effect so Refresh Status can show it (some hosts may not persist worker-thread updates).
static std::map<OfxImageEffectHandle, std::string> g_debugInfoCache;

// Pending Last Debug Info update (per effect). Background threads store here; applied on main thread in onInstanceChanged.
static std::map<OfxImageEffectHandle, std::string> g_pendingDebugInfoUpdate;

// Re-read current "Prompts List" from the host for this effect (so we merge into latest value, not snapshot at click time).
static std::string getPromptsListFromEffect(OfxImageEffectHandle effect)
{
    Suites s = fetchSuites();
    if (!s.ie || !s.params) return "";
    OfxParamSetHandle pset = nullptr;
    s.ie->getParamSet(effect, &pset);
    if (!pset) return "";
    return getStringParam(s.params, pset, "Prompts List");
}

// Set any string param from any thread (for Prompts List, etc.)
static void setStringParam(OfxImageEffectHandle effect, const char *paramName, const std::string &value)
{
    Suites s = fetchSuites();
    if (!s.ie || !s.params) return;
    OfxParamSetHandle pset = nullptr;
    s.ie->getParamSet(effect, &pset);
    if (!pset) return;
    OfxParamHandle h = nullptr;
    s.params->paramGetHandle(pset, paramName, &h, nullptr);
    if (h) s.params->paramSetValue(h, value.c_str());
    if (paramName && std::strcmp(paramName, "Prompts List") == 0)
        g_promptsListCache[effect] = value;
    if (paramName && std::strcmp(paramName, "Status Messages") == 0)
        g_statusMessageCache[effect] = value;
    if (paramName && std::strcmp(paramName, "Last Debug Info") == 0)
        g_debugInfoCache[effect] = value;
}

// Set any int param from any thread (for Start/End Frame after Browse)
static void setIntParam(OfxImageEffectHandle effect, const char *paramName, int value)
{
    Suites s = fetchSuites();
    if (!s.ie || !s.params) return;
    OfxParamSetHandle pset = nullptr;
    s.ie->getParamSet(effect, &pset);
    if (!pset) return;
    OfxParamHandle h = nullptr;
    s.params->paramGetHandle(pset, paramName, &h, nullptr);
    if (h) s.params->paramSetValue(h, value);
}

// Enable/disable a button param (e.g. View Output) from any thread.
static void setButtonEnabled(OfxImageEffectHandle effect, const char *paramName, bool enabled)
{
    Suites s = fetchSuites();
    if (!s.ie || !s.params || !s.prop) return;
    OfxParamSetHandle pset = nullptr;
    s.ie->getParamSet(effect, &pset);
    if (!pset) return;
    OfxParamHandle h = nullptr;
    s.params->paramGetHandle(pset, paramName, &h, nullptr);
    if (!h) return;
    OfxPropertySetHandle props = nullptr;
    s.params->paramGetPropertySet(h, &props);
    if (!props) return;
    s.prop->propSetInt(props, kOfxParamPropEnabled, 0, enabled ? 1 : 0);
}


// ---------------------------------------------------------------------------
// JSON string escaping (no external library)
// ---------------------------------------------------------------------------
static std::string jsonEscape(const std::string &s)
{
    std::string out;
    out.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"':  out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n";  break;
            case '\r': out += "\\r";  break;
            case '\t': out += "\\t";  break;
            default:
                if (c < 0x20) { char buf[8]; sprintf_s(buf, "\\u%04x", c); out += buf; }
                else out += (char)c;
                break;
        }
    }
    return out;
}

// Extract a string value from a JSON key — minimal parser, no dependencies.
static std::string jsonGetString(const std::string &json, const std::string &key)
{
    std::string needle = "\"" + key + "\"";
    size_t pos = json.find(needle);
    if (pos == std::string::npos) return "";
    pos = json.find(':', pos + needle.size());
    if (pos == std::string::npos) return "";
    pos = json.find('"', pos + 1);
    if (pos == std::string::npos) return "";
    size_t end = pos + 1;
    while (end < json.size()) {
        if (json[end] == '\\') { end += 2; continue; }
        if (json[end] == '"')  break;
        ++end;
    }
    return json.substr(pos + 1, end - pos - 1);
}

// Extract the "prompts" array as substring (from "prompts": [ to matching ]).
// Returns empty string if not found. Used to build process_sequence body.
static std::string jsonGetPromptsArray(const std::string &json)
{
    const std::string needle("\"prompts\"");
    size_t pos = json.find(needle);
    if (pos == std::string::npos) return "";
    pos = json.find('[', pos + needle.size());
    if (pos == std::string::npos) return "";
    size_t start = pos;
    int depth = 1;
    ++pos;
    while (pos < json.size() && depth > 0) {
        if (json[pos] == '[') ++depth;
        else if (json[pos] == ']') --depth;
        ++pos;
    }
    if (depth != 0) return "";
    return json.substr(start, pos - start);
}

// Count prompt entries (object_id) in prompts array for next id
static int jsonCountPrompts(const std::string &json)
{
    std::string arr = jsonGetPromptsArray(json);
    if (arr.empty()) return 0;
    int count = 0;
    size_t i = 0;
    while ((i = arr.find("\"frame_index\"", i)) != std::string::npos) {
        ++count;
        ++i;
    }
    return count;
}

// Extract JSON array value as substring (e.g. "boxes" -> "[[1,2,3,4]]")
static std::string jsonGetArray(const std::string &json, const std::string &key)
{
    std::string needle = "\"" + key + "\"";
    size_t pos = json.find(needle);
    if (pos == std::string::npos) return "";
    pos = json.find('[', pos + needle.size());
    if (pos == std::string::npos) return "";
    int depth = 1;
    size_t start = pos;
    ++pos;
    while (pos < json.size() && depth > 0) {
        if (json[pos] == '[') ++depth;
        else if (json[pos] == ']') --depth;
        ++pos;
    }
    if (depth != 0) return "";
    return json.substr(start, pos - start);
}

// True if JSON array string contains at least one element (i.e. not empty "[]", allowing whitespace).
static bool jsonArrayHasElements(const std::string &arr)
{
    if (arr.empty()) return false;
    size_t i = 0;
    while (i < arr.size() && (arr[i] == ' ' || arr[i] == '\t' || arr[i] == '\r' || arr[i] == '\n')) ++i;
    if (i >= arr.size() || arr[i] != '[') return false;
    ++i;
    while (i < arr.size() && (arr[i] == ' ' || arr[i] == '\t' || arr[i] == '\r' || arr[i] == '\n')) ++i;
    // Empty array is immediately closed.
    if (i < arr.size() && arr[i] == ']') return false;
    return true;
}

// Split JSON array of arrays into list of array strings (e.g. "[[1,2,3,4],[5,6,7,8]]" -> ["[1,2,3,4]", "[5,6,7,8]"])
static void jsonSplitBoxes(const std::string &boxesArr, std::vector<std::string> &out)
{
    out.clear();
    if (boxesArr.empty() || boxesArr[0] != '[') return;
    size_t i = 1;
    while (i < boxesArr.size()) {
        while (i < boxesArr.size() && (boxesArr[i] == ' ' || boxesArr[i] == '\t' || boxesArr[i] == '\r' || boxesArr[i] == '\n' || boxesArr[i] == ',')) ++i;
        if (i >= boxesArr.size() || boxesArr[i] != '[') break;
        int depth = 1;
        size_t start = i++;
        while (i < boxesArr.size() && depth > 0) {
            if (boxesArr[i] == '[') ++depth;
            else if (boxesArr[i] == ']') --depth;
            ++i;
        }
        out.push_back(boxesArr.substr(start, i - start));
    }
}

// ---------------------------------------------------------------------------
// URL parsing
// ---------------------------------------------------------------------------
struct ParsedUrl {
    std::wstring    host;
    std::wstring    path;
    INTERNET_PORT   port;
    bool            isHttps;
};

static ParsedUrl parseUrl(const std::string &rawUrl)
{
    ParsedUrl r;
    r.port    = 80;
    r.isHttps = false;
    r.path    = L"/";

    std::string u = rawUrl;
    if (u.compare(0, 8, "https://") == 0) {
        r.isHttps = true;
        r.port    = 443;
        u = u.substr(8);
    } else if (u.compare(0, 7, "http://") == 0) {
        u = u.substr(7);
    }

    size_t slash = u.find('/');
    std::string hostPart;
    if (slash != std::string::npos) {
        hostPart = u.substr(0, slash);
        std::string pathStr = u.substr(slash);
        r.path = std::wstring(pathStr.begin(), pathStr.end());
    } else {
        hostPart = u;
    }

    size_t colon = hostPart.find(':');
    if (colon != std::string::npos) {
        r.port    = (INTERNET_PORT)std::stoi(hostPart.substr(colon + 1));
        hostPart  = hostPart.substr(0, colon);
    }
    r.host = std::wstring(hostPart.begin(), hostPart.end());
    return r;
}

// ---------------------------------------------------------------------------
// HTTP result — carries the status code, raw body, and any network error.
// statusCode == 0 means a network-level failure (no HTTP response received).
// ---------------------------------------------------------------------------
struct HttpResult {
    int         statusCode;  // e.g. 200, 404, 500 — 0 = network failure
    std::string body;        // raw response body
    std::string error;       // non-empty only on network failure
};

// Truncate a string for display in the status panel
static std::string truncate(const std::string &s, size_t maxLen = 300)
{
    return s.size() <= maxLen ? s : s.substr(0, maxLen) + "...";
}

// ---------------------------------------------------------------------------
// WinHTTP — core request function (synchronous, called from background thread)
// receiveTimeoutMs: used for send and receive; connect uses 10s. Default 10s; use 120000 for process_sequence.
// ---------------------------------------------------------------------------
static HttpResult httpRequest(const std::string &baseUrl,
                               const std::string &endpoint,
                               const std::string &method,
                               const std::string &body,
                               DWORD receiveTimeoutMs = 10000)
{
    HttpResult result = { 0, "", "" };

    if (baseUrl.empty()) {
        result.error = "API Base URL is empty.";
        return result;
    }

    ParsedUrl url  = parseUrl(baseUrl);
    std::wstring wEndpoint(endpoint.begin(), endpoint.end());
    std::wstring fullPath = url.path;
    if (!fullPath.empty() && fullPath.back() == L'/') fullPath.pop_back();
    fullPath += wEndpoint;

    HINTERNET hSession = WinHttpOpen(L"MyTestOFX/1.0",
                                     WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                                     WINHTTP_NO_PROXY_NAME,
                                     WINHTTP_NO_PROXY_BYPASS, 0);
    if (!hSession) { result.error = "WinHttpOpen failed."; return result; }

    HINTERNET hConnect = WinHttpConnect(hSession, url.host.c_str(), url.port, 0);
    if (!hConnect) {
        WinHttpCloseHandle(hSession);
        result.error = "Cannot connect to " + baseUrl;
        return result;
    }

    DWORD flags = url.isHttps ? WINHTTP_FLAG_SECURE : 0;
    std::wstring wMethod(method.begin(), method.end());
    HINTERNET hReq = WinHttpOpenRequest(hConnect, wMethod.c_str(), fullPath.c_str(),
                                         nullptr, WINHTTP_NO_REFERER,
                                         WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
    if (!hReq) {
        WinHttpCloseHandle(hConnect);
        WinHttpCloseHandle(hSession);
        result.error = "WinHttpOpenRequest failed.";
        return result;
    }

    DWORD connectTimeout = 10000;
    WinHttpSetOption(hReq, WINHTTP_OPTION_CONNECT_TIMEOUT, &connectTimeout, sizeof(DWORD));
    WinHttpSetOption(hReq, WINHTTP_OPTION_SEND_TIMEOUT,    &receiveTimeoutMs, sizeof(DWORD));
    WinHttpSetOption(hReq, WINHTTP_OPTION_RECEIVE_TIMEOUT, &receiveTimeoutMs, sizeof(DWORD));

    BOOL ok = FALSE;
    if (!body.empty()) {
        const WCHAR *hdrs = L"Content-Type: application/json\r\n";
        ok = WinHttpSendRequest(hReq, hdrs, (DWORD)-1L,
                                (LPVOID)body.c_str(), (DWORD)body.size(),
                                (DWORD)body.size(), 0);
    } else {
        ok = WinHttpSendRequest(hReq,
                                WINHTTP_NO_ADDITIONAL_HEADERS, 0,
                                WINHTTP_NO_REQUEST_DATA, 0, 0, 0);
    }

    if (ok && WinHttpReceiveResponse(hReq, nullptr)) {
        // Read HTTP status code
        DWORD statusCode = 0;
        DWORD statusCodeSize = sizeof(DWORD);
        WinHttpQueryHeaders(hReq,
                            WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                            WINHTTP_HEADER_NAME_BY_INDEX,
                            &statusCode, &statusCodeSize,
                            WINHTTP_NO_HEADER_INDEX);
        result.statusCode = (int)statusCode;

        // Read response body (cap at 256KB so we don't hang if server keeps connection open)
        const size_t maxBody = 256 * 1024;
        DWORD avail = 0;
        while (result.body.size() < maxBody && WinHttpQueryDataAvailable(hReq, &avail) && avail > 0) {
            if (avail > maxBody - result.body.size()) avail = (DWORD)(maxBody - result.body.size());
            std::string chunk(avail, '\0');
            DWORD read = 0;
            WinHttpReadData(hReq, &chunk[0], avail, &read);
            chunk.resize(read);
            result.body += chunk;
            if (read == 0) break;
        }
    } else {
        result.error = "Request failed (WinError " +
                       std::to_string(GetLastError()) + ")";
    }

    WinHttpCloseHandle(hReq);
    WinHttpCloseHandle(hConnect);
    WinHttpCloseHandle(hSession);

    return result;
}

// API v1 prefix (same as api_plugin / Nuke Samurai API)
static const char *API_V1 = "/api/v1";

// Persistent HTTP session — reuse for POST then GET status then GET download_all so server session cookie is sent (API requires session).
struct HttpSession {
    HINTERNET     hSession;
    HINTERNET     hConnect;
    std::string   baseUrl;
    ParsedUrl     url;
};
static HttpSession *httpSessionOpen(const std::string &baseUrl)
{
    if (baseUrl.empty()) return nullptr;
    HttpSession *s = new HttpSession();
    s->baseUrl = baseUrl;
    s->url = parseUrl(baseUrl);
    s->hSession = WinHttpOpen(L"MyTestOFX/1.0",
                              WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                              WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!s->hSession) { delete s; return nullptr; }
    s->hConnect = WinHttpConnect(s->hSession, s->url.host.c_str(), s->url.port, 0);
    if (!s->hConnect) { WinHttpCloseHandle(s->hSession); delete s; return nullptr; }
    return s;
}
static void httpSessionClose(HttpSession *s)
{
    if (!s) return;
    if (s->hConnect) WinHttpCloseHandle(s->hConnect);
    if (s->hSession) WinHttpCloseHandle(s->hSession);
    delete s;
}
static HttpResult httpSessionRequest(HttpSession *s, const std::string &endpoint,
                                      const std::string &method, const std::string &body,
                                      DWORD receiveTimeoutMs = 10000)
{
    HttpResult result = { 0, "", "" };
    if (!s || !s->hConnect) { result.error = "No session."; return result; }
    std::wstring wEndpoint(endpoint.begin(), endpoint.end());
    std::wstring fullPath = s->url.path;
    if (!fullPath.empty() && fullPath.back() == L'/') fullPath.pop_back();
    fullPath += wEndpoint;
    DWORD flags = s->url.isHttps ? WINHTTP_FLAG_SECURE : 0;
    std::wstring wMethod(method.begin(), method.end());
    HINTERNET hReq = WinHttpOpenRequest(s->hConnect, wMethod.c_str(), fullPath.c_str(),
                                        nullptr, WINHTTP_NO_REFERER,
                                        WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
    if (!hReq) { result.error = "WinHttpOpenRequest failed."; return result; }
    DWORD connectTimeout = 10000;
    WinHttpSetOption(hReq, WINHTTP_OPTION_CONNECT_TIMEOUT, &connectTimeout, sizeof(DWORD));
    WinHttpSetOption(hReq, WINHTTP_OPTION_SEND_TIMEOUT,    &receiveTimeoutMs, sizeof(DWORD));
    WinHttpSetOption(hReq, WINHTTP_OPTION_RECEIVE_TIMEOUT, &receiveTimeoutMs, sizeof(DWORD));
    BOOL ok = FALSE;
    if (!body.empty()) {
        const WCHAR *hdrs = L"Content-Type: application/json\r\n";
        ok = WinHttpSendRequest(hReq, hdrs, (DWORD)-1L, (LPVOID)body.c_str(), (DWORD)body.size(), (DWORD)body.size(), 0);
    } else {
        ok = WinHttpSendRequest(hReq, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0);
    }
    if (ok && WinHttpReceiveResponse(hReq, nullptr)) {
        DWORD statusCode = 0, statusCodeSize = sizeof(DWORD);
        WinHttpQueryHeaders(hReq, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                           WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &statusCodeSize, WINHTTP_NO_HEADER_INDEX);
        result.statusCode = (int)statusCode;
        const size_t maxBody = 256 * 1024;
        DWORD avail = 0;
        while (result.body.size() < maxBody && WinHttpQueryDataAvailable(hReq, &avail) && avail > 0) {
            if (avail > maxBody - result.body.size()) avail = (DWORD)(maxBody - result.body.size());
            std::string chunk(avail, '\0');
            DWORD read = 0;
            WinHttpReadData(hReq, &chunk[0], avail, &read);
            chunk.resize(read);
            result.body += chunk;
            if (read == 0) break;
        }
    } else {
        result.error = "Request failed (WinError " + std::to_string(GetLastError()) + ")";
    }
    WinHttpCloseHandle(hReq);
    return result;
}
static int httpSessionGetToFile(HttpSession *s, const std::string &endpoint,
                                 const std::string &filePath, std::string &outError, DWORD receiveTimeoutMs)
{
    outError.clear();
    if (!s || !s->hConnect) { outError = "No session."; return 0; }
    std::wstring wEndpoint(endpoint.begin(), endpoint.end());
    std::wstring fullPath = s->url.path;
    if (!fullPath.empty() && fullPath.back() == L'/') fullPath.pop_back();
    fullPath += wEndpoint;
    DWORD flags = s->url.isHttps ? WINHTTP_FLAG_SECURE : 0;
    HINTERNET hReq = WinHttpOpenRequest(s->hConnect, L"GET", fullPath.c_str(),
                                         nullptr, WINHTTP_NO_REFERER,
                                         WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
    if (!hReq) { outError = "WinHttpOpenRequest failed."; return 0; }
    DWORD connTimeout = 30000;
    WinHttpSetOption(hReq, WINHTTP_OPTION_CONNECT_TIMEOUT, &connTimeout, sizeof(DWORD));
    WinHttpSetOption(hReq, WINHTTP_OPTION_RECEIVE_TIMEOUT, &receiveTimeoutMs, sizeof(DWORD));
    if (!WinHttpSendRequest(hReq, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) ||
        !WinHttpReceiveResponse(hReq, nullptr)) {
        outError = "Request failed (WinError " + std::to_string(GetLastError()) + ")";
        WinHttpCloseHandle(hReq);
        return 0;
    }
    DWORD statusCode = 0, statusCodeSize = sizeof(DWORD);
    WinHttpQueryHeaders(hReq, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                        WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &statusCodeSize, WINHTTP_NO_HEADER_INDEX);
    int code = (int)statusCode;
    if (code != 200) {
        WinHttpCloseHandle(hReq);
        outError = "HTTP " + std::to_string(code);
        return code;
    }
    HANDLE hFile = CreateFileA(filePath.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (hFile == INVALID_HANDLE_VALUE) {
        outError = "Cannot create file: " + filePath;
        WinHttpCloseHandle(hReq);
        return code;
    }
    DWORD avail = 0;
    while (WinHttpQueryDataAvailable(hReq, &avail) && avail > 0) {
        std::string chunk(avail, '\0');
        DWORD read = 0;
        WinHttpReadData(hReq, &chunk[0], avail, &read);
        chunk.resize(read);
        DWORD written = 0;
        WriteFile(hFile, chunk.data(), (DWORD)chunk.size(), &written, nullptr);
    }
    CloseHandle(hFile);
    WinHttpCloseHandle(hReq);
    return code;
}

// Named wrappers — return full HttpResult for diagnostic reporting (one-off requests, no session)
static HttpResult httpGet (const std::string &base, const std::string &ep)
{
    return httpRequest(base, ep, "GET", "");
}
static HttpResult httpPost(const std::string &base, const std::string &ep,
                            const std::string &json,
                            DWORD timeoutMs = 10000)
{
    return httpRequest(base, ep, "POST", json, timeoutMs);
}

// GET binary response and write to file (for download_all). Returns status code; 0 = network error.
static int httpGetToFile(const std::string &baseUrl, const std::string &endpoint,
                          const std::string &filePath, std::string &outError, DWORD receiveTimeoutMs)
{
    outError.clear();
    if (baseUrl.empty()) { outError = "API Base URL is empty."; return 0; }
    ParsedUrl url = parseUrl(baseUrl);
    std::wstring wEndpoint(endpoint.begin(), endpoint.end());
    std::wstring fullPath = url.path;
    if (!fullPath.empty() && fullPath.back() == L'/') fullPath.pop_back();
    fullPath += wEndpoint;

    HINTERNET hSession = WinHttpOpen(L"MyTestOFX/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                                     WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!hSession) { outError = "WinHttpOpen failed."; return 0; }
    HINTERNET hConnect = WinHttpConnect(hSession, url.host.c_str(), url.port, 0);
    if (!hConnect) { WinHttpCloseHandle(hSession); outError = "WinHttpConnect failed."; return 0; }
    DWORD flags = url.isHttps ? WINHTTP_FLAG_SECURE : 0;
    HINTERNET hReq = WinHttpOpenRequest(hConnect, L"GET", fullPath.c_str(),
                                       nullptr, WINHTTP_NO_REFERER,
                                       WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
    if (!hReq) { WinHttpCloseHandle(hConnect); WinHttpCloseHandle(hSession); outError = "WinHttpOpenRequest failed."; return 0; }
    DWORD connTimeout = 30000;
    WinHttpSetOption(hReq, WINHTTP_OPTION_CONNECT_TIMEOUT, &connTimeout, sizeof(DWORD));
    WinHttpSetOption(hReq, WINHTTP_OPTION_RECEIVE_TIMEOUT, &receiveTimeoutMs, sizeof(DWORD));
    if (!WinHttpSendRequest(hReq, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) ||
        !WinHttpReceiveResponse(hReq, nullptr)) {
        outError = "Request failed (WinError " + std::to_string(GetLastError()) + ")";
        WinHttpCloseHandle(hReq); WinHttpCloseHandle(hConnect); WinHttpCloseHandle(hSession);
        return 0;
    }
    DWORD statusCode = 0, statusCodeSize = sizeof(DWORD);
    WinHttpQueryHeaders(hReq, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                        WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &statusCodeSize, WINHTTP_NO_HEADER_INDEX);
    int code = (int)statusCode;
    if (code != 200) {
        WinHttpCloseHandle(hReq); WinHttpCloseHandle(hConnect); WinHttpCloseHandle(hSession);
        outError = "HTTP " + std::to_string(code);
        return code;
    }
    HANDLE hFile = CreateFileA(filePath.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                               CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (hFile == INVALID_HANDLE_VALUE) {
        outError = "Cannot create file: " + filePath;
        WinHttpCloseHandle(hReq); WinHttpCloseHandle(hConnect); WinHttpCloseHandle(hSession);
        return code;
    }
    DWORD avail = 0;
    while (WinHttpQueryDataAvailable(hReq, &avail) && avail > 0) {
        std::string chunk(avail, '\0');
        DWORD read = 0;
        WinHttpReadData(hReq, &chunk[0], avail, &read);
        chunk.resize(read);
        DWORD written = 0;
        WriteFile(hFile, chunk.data(), (DWORD)chunk.size(), &written, nullptr);
    }
    CloseHandle(hFile);
    WinHttpCloseHandle(hReq);
    WinHttpCloseHandle(hConnect);
    WinHttpCloseHandle(hSession);
    return code;
}

// ---------------------------------------------------------------------------
// Model / method index → name
// ---------------------------------------------------------------------------
static const char *modelName(int idx)
{
    switch (idx) { case 0: return "matanyone"; case 1: return "sam2"; case 2: return "sam3"; }
    return "matanyone";
}

static const char *alphaMaskName(int idx)
{
    switch (idx) { case 0: return "sam2_auto"; case 1: return "manual"; case 2: return "text_prompt"; }
    return "sam2_auto";
}

// Optional: ask host to redraw (OFX Dialog suite). Silhouette may support this so Status updates are visible during Generate.
static void notifyHostRedraw()
{
    if (!gHost) return;
    struct OfxDialogSuiteV1 { OfxStatus (*RequestDialog)(void*); OfxStatus (*NotifyRedrawPending)(void); };
    const OfxDialogSuiteV1 *dialog = (const OfxDialogSuiteV1 *)gHost->fetchSuite(gHost->host, "OfxDialogSuite", 1);
    if (dialog && dialog->NotifyRedrawPending) dialog->NotifyRedrawPending();
}

// Status-update helper callable from any thread. Caches message and notifies host to redraw when possible.
static void updateStatus(OfxImageEffectHandle effect, const std::string &msg)
{
    g_statusMessageCache[effect] = msg;
    Suites s = fetchSuites();
    if (!s.ie || !s.params) return;
    OfxParamSetHandle pset = nullptr;
    s.ie->getParamSet(effect, &pset);
    if (!pset) return;
    OfxParamHandle h = nullptr;
    s.params->paramGetHandle(pset, "Status Messages", &h, nullptr);
    if (h) s.params->paramSetValue(h, msg.c_str());
    notifyHostRedraw();
}

// ---------------------------------------------------------------------------
// Select folder (Windows IFileOpenDialog) — match api_plugin _browse_input_folder
// Returns selected folder path (UTF-8) or empty if cancelled.
// ---------------------------------------------------------------------------
static std::string openFolderDialog()
{
    std::string result;
    HRESULT hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (FAILED(hr) && hr != RPC_E_CHANGED_MODE)
        return result;
    IFileOpenDialog *pDialog = nullptr;
    hr = CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&pDialog));
    if (!SUCCEEDED(hr) || !pDialog) {
        CoUninitialize();
        return result;
    }
    DWORD opts = 0;
    pDialog->GetOptions(&opts);
    pDialog->SetOptions(opts | FOS_PICKFOLDERS);
    hr = pDialog->Show(nullptr);
    if (SUCCEEDED(hr)) {
        IShellItem *pItem = nullptr;
        hr = pDialog->GetResult(&pItem);
        if (SUCCEEDED(hr) && pItem) {
            PWSTR pPath = nullptr;
            hr = pItem->GetDisplayName(SIGDN_FILESYSPATH, &pPath);
            if (SUCCEEDED(hr) && pPath) {
                int len = WideCharToMultiByte(CP_UTF8, 0, pPath, -1, nullptr, 0, nullptr, nullptr);
                if (len > 0) {
                    result.resize(len - 1);
                    WideCharToMultiByte(CP_UTF8, 0, pPath, -1, &result[0], len, nullptr, nullptr);
                }
                CoTaskMemFree(pPath);
            }
            pItem->Release();
        }
    }
    pDialog->Release();
    CoUninitialize();
    return result;
}

// Convert Windows path to Linux path (match api_plugin convert_windows_to_linux_path).
// Server expects paths under /data/shared; C:\path -> /data/shared/path, UNC -> /data/shared/...
static std::string convertWindowsToLinuxPath(const std::string &windowsPath,
                                              const char *serverPrefix = "/data/shared")
{
    if (windowsPath.empty()) return windowsPath;
    std::string path = windowsPath;
    for (size_t i = 0; i < path.size(); ++i)
        if (path[i] == '\\') path[i] = '/';
    std::string prefix = serverPrefix ? serverPrefix : "";
    if (!prefix.empty() && prefix.back() == '/') prefix.pop_back();
    // UNC: //server/share/path -> prefix/share/path (drop server only) or prefix/path (drop server+share)
    if (path.size() >= 2 && path[0] == '/' && path[1] == '/') {
        path = path.substr(2);
        while (!path.empty() && path[0] == '/') path = path.substr(1);
        size_t slash = path.find('/');
        if (slash != std::string::npos) {
            path = path.substr(slash + 1);  // drop server name
            slash = path.find('/');
            if (slash != std::string::npos)
                path = path.substr(slash + 1);  // drop share name (match keep_share_name=False)
        }
        return prefix + "/" + path;
    }
    // Drive letter: C:/foo -> prefix/foo
    size_t colon = path.find(':');
    if (colon != std::string::npos && colon < path.size()) {
        path = path.substr(colon + 1);
        while (!path.empty() && path[0] == '/') path = path.substr(1);
        return prefix + "/" + path;
    }
    return path;
}

// Sequence info from directory (match api_plugin _sequence_info_from_directory)
// Returns (template_path, start_frame, end_frame). template_path empty if no EXR sequence.
struct SequenceInfo { std::string templatePath; int startFrame; int endFrame; };
static SequenceInfo sequenceInfoFromDirectory(const std::string &directory)
{
    SequenceInfo out = { "", 0, 0 };
    std::string pattern = directory;
    if (!pattern.empty() && pattern.back() != '\\' && pattern.back() != '/')
        pattern += "\\";
    pattern += "*.exr";
    std::wstring wpattern(pattern.begin(), pattern.end());
    WIN32_FIND_DATAW fd = {};
    HANDLE h = FindFirstFileW(wpattern.c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE)
        return out;
    std::vector<std::pair<std::string, int>> entries;  // (basename, frame_number)
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
        std::wstring wname(fd.cFileName);
        int n = WideCharToMultiByte(CP_UTF8, 0, wname.c_str(), (int)wname.size(), nullptr, 0, nullptr, nullptr);
        std::string name(n, '\0');
        if (n > 0) WideCharToMultiByte(CP_UTF8, 0, wname.c_str(), (int)wname.size(), &name[0], n, nullptr, nullptr);
        if (name.size() < 5) continue;
        std::string base = name.substr(0, name.size() - 4);  // without .exr
        int i = (int)base.size() - 1;
        while (i >= 0 && base[i] >= '0' && base[i] <= '9') --i;
        int digitsStart = i + 1;
        if (digitsStart >= (int)base.size()) continue;
        std::string digits = base.substr(digitsStart);
        int frame = 0;
        for (char c : digits) { if (c < '0' || c > '9') { frame = -1; break; } frame = frame * 10 + (c - '0'); }
        if (frame >= 0)
            entries.push_back({ name, frame });
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    if (entries.empty()) return out;
    std::sort(entries.begin(), entries.end(), [](const auto &a, const auto &b) { return a.second < b.second; });
    int startFrame = entries.front().second;
    int endFrame = entries.back().second;
    std::string sample = entries.front().first;
    std::string base = sample.substr(0, sample.size() - 4);
    int i = (int)base.size() - 1;
    while (i >= 0 && base[i] >= '0' && base[i] <= '9') --i;
    int pad = (int)base.size() - 1 - i;
    char fmt[32];
    sprintf_s(fmt, "%%0%dd", pad > 0 && pad <= 10 ? pad : 4);
    std::string prefix = base.substr(0, i + 1);
    std::string templatePath = directory;
    if (!templatePath.empty() && templatePath.back() != '\\') templatePath += "\\";
    templatePath += prefix + fmt + ".exr";
    out.templatePath = templatePath;
    out.startFrame = startFrame;
    out.endFrame = endFrame;
    return out;
}

// ---------------------------------------------------------------------------
// Task context — snapshot of all param values captured on the main thread
// before handing off to the worker thread
// ---------------------------------------------------------------------------
struct TaskContext {
    OfxImageEffectHandle effect;
    std::string apiUrl;
    std::string filePath;
    int         startFrame;
    int         endFrame;
    int         modelIdx;
    int         erode;
    int         dilate;
    int         maxSize;
    int         alphaMaskIdx;
    int         reverseTracking;
    std::string textPrompt;
    std::string outputDir;
    std::string promptsList;
};

static TaskContext captureContext(OfxImageEffectHandle effect,
                                   const Suites &s)
{
    TaskContext ctx = {};
    ctx.effect = effect;

    OfxParamSetHandle pset = nullptr;
    s.ie->getParamSet(effect, &pset);
    if (!pset) return ctx;

    ctx.apiUrl         = getStringParam(s.params, pset, "API Base URL");
    ctx.filePath       = getStringParam(s.params, pset, "File Path (Input A)");
    ctx.textPrompt     = getStringParam(s.params, pset, "SAM3 Text Prompt");
    ctx.outputDir      = getStringParam(s.params, pset, "Output Directory");
    ctx.promptsList    = getStringParam(s.params, pset, "Prompts List");
    // If host did not persist our programmatic update (e.g. from background thread), use last value we set.
    static const char *defaultPromptsJson = "{\"reverse_tracking\":false,\"prompts\":[]}";
    auto it = g_promptsListCache.find(effect);
    if (it != g_promptsListCache.end() && !it->second.empty() &&
        (ctx.promptsList.empty() || ctx.promptsList == defaultPromptsJson))
        ctx.promptsList = it->second;
    ctx.startFrame     = getIntParam(s.params, pset, "Start Frame");
    ctx.endFrame       = getIntParam(s.params, pset, "End Frame");
    ctx.modelIdx       = 0;  // Matanyone only (no dropdown, match api_plugin)
    ctx.erode          = getIntParam(s.params, pset, "Erode");
    ctx.dilate         = getIntParam(s.params, pset, "Dilate");
    {  // Max Size: choice 0=1080, 1=2160, 2=4096 (match 5.1 dropdown)
        int idx = getIntParam(s.params, pset, "Max Size");
        if (idx == 1) ctx.maxSize = 2160;
        else if (idx == 2) ctx.maxSize = 4096;
        else ctx.maxSize = 1080;
    }
    ctx.alphaMaskIdx   = getIntParam(s.params, pset, "Alpha Mask Method");
    ctx.reverseTracking = getIntParam(s.params, pset, "Reverse Tracking");

    if (ctx.apiUrl.empty()) ctx.apiUrl = "http://localhost:8000";
    return ctx;
}

// ---------------------------------------------------------------------------
// Build the final status string from an HttpResult.
// Format:  "Response: <code> <body>"   — on success
//          "Error: <reason>"           — on network failure
// ---------------------------------------------------------------------------
static std::string formatResult(const HttpResult &r)
{
    if (!r.error.empty())
        return "Error: " + r.error;

    // Extract semantic fields for a human-readable summary
    std::string taskId  = jsonGetString(r.body, "task_id");
    std::string message = jsonGetString(r.body, "message");
    std::string errMsg  = jsonGetString(r.body, "error");
    std::string status  = jsonGetString(r.body, "status");

    std::string summary;
    if      (!taskId.empty())  summary = "Task ID: " + taskId;
    else if (!message.empty()) summary = message;
    else if (!errMsg.empty())  summary = "API error: " + errMsg;
    else if (!status.empty())  summary = status;
    else                       summary = truncate(r.body);

    return "Response: " + std::to_string(r.statusCode) + " — " + summary;
}

// ---------------------------------------------------------------------------
// Button handlers — fast UI actions run synchronously on host thread so params
// repaint immediately. Long jobs (Generate, Create Selection) stay on std::thread.
// ---------------------------------------------------------------------------

// Check Server: run synchronously with short timeout so Status Messages updates before return (host redraws).
static void syncCheckServer(TaskContext ctx)
{
    std::string ep(API_V1);
    ep += "/health";
    updateStatus(ctx.effect, "Checking " + ep + " ...");
    // 5s timeout — health should be fast; avoids UI appearing stuck for 10s
    HttpResult r = httpRequest(ctx.apiUrl, ep, "GET", "", 5000);
    if (!r.error.empty())
        updateStatus(ctx.effect, "Error: " + r.error);
    else
        updateStatus(ctx.effect, "Server OK — " + std::to_string(r.statusCode) + " " + truncate(r.body));
}


static void threadSet(TaskContext ctx)
{
    // Local action — no HTTP call
    updateStatus(ctx.effect, "API URL set to: " + ctx.apiUrl);
}

// Open the current Output Directory in Explorer (host thread only).
static void syncViewOutput(TaskContext ctx)
{
    if (ctx.outputDir.empty()) {
        updateStatus(ctx.effect, "Output Directory is empty. Run Generate first.");
        return;
    }
    // Best-effort: launch Explorer on the output folder.
    std::string cmd = "explorer \"" + ctx.outputDir + "\"";
    system(cmd.c_str());
    updateStatus(ctx.effect, "Opened output folder: " + ctx.outputDir);
}

static void threadUpdatePath(TaskContext ctx)
{
    updateStatus(ctx.effect, "Input path updated: " +
                             (ctx.filePath.empty() ? "(empty)" : ctx.filePath));
}

// Update input path + frame range based on current File Path (Input A).
// Runs on host thread so params repaint immediately.
static void syncUpdatePathFromInput(TaskContext ctx)
{
    std::string p = ctx.filePath;
    if (p.empty()) {
        updateStatus(ctx.effect, "Error: File Path (Input A) is empty.");
        return;
    }

    auto isDir = [](const std::string &path) -> bool {
        DWORD attrs = GetFileAttributesA(path.c_str());
        return attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY);
    };
    auto fileExists = [](const std::string &path) -> bool {
        DWORD attrs = GetFileAttributesA(path.c_str());
        return attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_DIRECTORY);
    };
    auto dirname = [](const std::string &path) -> std::string {
        size_t s1 = path.find_last_of('\\');
        size_t s2 = path.find_last_of('/');
        size_t pos = std::string::npos;
        if (s1 == std::string::npos) pos = s2;
        else if (s2 == std::string::npos) pos = s1;
        else pos = (s1 > s2) ? s1 : s2; // avoid std::max macro issues on Windows
        if (pos == std::string::npos) return "";
        return path.substr(0, pos);
    };

    std::string folder = isDir(p) ? p : dirname(p);
    if (folder.empty()) {
        updateStatus(ctx.effect, "Error: Could not determine folder from File Path (Input A).");
        return;
    }

    SequenceInfo info = sequenceInfoFromDirectory(folder);
    if (info.templatePath.empty()) {
        updateStatus(ctx.effect, "No EXR sequence found in: " + folder);
        return;
    }

    int startFrame = info.startFrame;
    int endFrame   = info.endFrame;

    // If user entered a concrete file path and it exists, and the detected range doesn't include it, snap to that frame.
    if (!isDir(p) && p.find('%') == std::string::npos && fileExists(p)) {
        std::string base = p;
        size_t dot = base.rfind('.');
        if (dot != std::string::npos) base = base.substr(0, dot);
        int i = (int)base.size() - 1;
        while (i >= 0 && base[i] >= '0' && base[i] <= '9') --i;
        int digits = (int)base.size() - 1 - i;
        if (digits > 0) {
            std::string ds = base.substr(i + 1);
            int frame = 0;
            bool ok = true;
            for (char c : ds) { if (c < '0' || c > '9') { ok = false; break; } frame = frame * 10 + (c - '0'); }
            if (ok && frame > 0 && (frame < startFrame || frame > endFrame)) {
                startFrame = frame;
                endFrame   = frame;
            }
        }
    }

    setStringParam(ctx.effect, "File Path (Input A)", info.templatePath);
    setIntParam(ctx.effect, "Start Frame", startFrame);
    setIntParam(ctx.effect, "End Frame", endFrame);
    updateStatus(ctx.effect, "Input updated: " + info.templatePath + " (frames " +
                 std::to_string(startFrame) + "-" + std::to_string(endFrame) + ")");
}

// Browse for folder — must run on host thread so path/frame params repaint immediately after dialog closes.
static void syncBrowseFolder(TaskContext ctx)
{
    updateStatus(ctx.effect, "Select EXR sequence folder...");
    std::string folder = openFolderDialog();
    if (folder.empty()) {
        updateStatus(ctx.effect, "Cancelled.");
        return;
    }
    SequenceInfo info = sequenceInfoFromDirectory(folder);
    if (info.templatePath.empty()) {
        updateStatus(ctx.effect, "No EXR sequence found in selected folder.");
        return;
    }
    setStringParam(ctx.effect, "File Path (Input A)", info.templatePath);
    setIntParam(ctx.effect, "Start Frame", info.startFrame);
    setIntParam(ctx.effect, "End Frame", info.endFrame);
    updateStatus(ctx.effect, "Folder set: " + info.templatePath + " (frames " +
                 std::to_string(info.startFrame) + "-" + std::to_string(info.endFrame) + ")");
}


// Browse for output directory — host thread so Output Directory updates immediately.
static void syncBrowseOutputFolder(TaskContext ctx)
{
    updateStatus(ctx.effect, "Select output directory...");
    std::string folder = openFolderDialog();
    if (folder.empty()) {
        updateStatus(ctx.effect, "Cancelled.");
        return;
    }
    setStringParam(ctx.effect, "Output Directory", folder);
    updateStatus(ctx.effect, "Output directory set: " + folder);
}


static void threadGenerate(TaskContext ctx)
{
    std::string promptsArr = jsonGetPromptsArray(ctx.promptsList);
    if (promptsArr.empty() || promptsArr == "[]") {
        updateStatus(ctx.effect, "Error: Prompts List is empty. Add at least one prompt (Create Selection or Create Text Prompt).");
        setStringParam(ctx.effect, "Status Messages", "Error: Prompts List is empty.");
        return;
    }
    if (ctx.outputDir.empty()) {
        updateStatus(ctx.effect, "Error: Output Directory not set.");
        return;
    }
    if (ctx.filePath.empty()) {
        updateStatus(ctx.effect, "Error: File Path (Input A) not set.");
        return;
    }

    // Match working script: convert Windows/UNC path from the UI into the Linux path the backend expects.
    // Your EXRs live under /data/shared/FOR_AI_ROTO_MIRAI on the Linux server.
    std::string sequencePath = convertWindowsToLinuxPath(ctx.filePath, "/data/shared/FOR_AI_ROTO_MIRAI");
    int genStart = ctx.startFrame;
    int genEnd   = ctx.endFrame;

    std::string ep(API_V1);
    ep += "/process_sequence?as_file=true&use_matanyone=true";
    std::ostringstream j;
    j << "{"
      << "\"sequence_path\":\""    << jsonEscape(sequencePath)              << "\","
      << "\"frame_range\":["        << genStart << "," << genEnd << "],"
      << "\"prompts\":"             << promptsArr                          << ","
      << "\"bits\":\"32-bit float\","
      << "\"original_fps\":24,\"target_fps\":24,"
      << "\"reverse\":"             << (ctx.reverseTracking ? "true" : "false") << ","
      << "\"matanyone_r_erode\":"   << ctx.erode                           << ","
      << "\"matanyone_r_dilate\":"  << ctx.dilate                          << ","
      << "\"matanyone_max_size\":"  << ctx.maxSize                         << "}";

    // Use one HTTP session for POST + status polling + download so server session cookie is sent (API requires session).
    HttpSession *http = httpSessionOpen(ctx.apiUrl);
    if (!http) {
        updateStatus(ctx.effect, "Error: Could not open HTTP session.");
        setStringParam(ctx.effect, "Status Messages", "Error: Could not open HTTP session.");
        return;
    }

    updateStatus(ctx.effect, "Calling process_sequence... (may take up to 2 min)");
    setStringParam(ctx.effect, "Status Messages", "Calling process_sequence... (may take up to 2 min)");
    {
        std::string dbg = "Sending POST to " + ep +
                          " | sequence_path=" + sequencePath +
                          " | frame_range=[" + std::to_string(genStart) + "," + std::to_string(genEnd) + "]";
        g_pendingDebugInfoUpdate[ctx.effect] = dbg;
        g_debugInfoCache[ctx.effect] = dbg;
        setStringParam(ctx.effect, "Last Debug Info", dbg);
    }
    HttpResult r = httpSessionRequest(http, ep, "POST", j.str(), 120000);
    if (!r.error.empty()) {
        httpSessionClose(http);
        updateStatus(ctx.effect, "Error: " + r.error);
        setStringParam(ctx.effect, "Status Messages", "Error: " + r.error);
        setStringParam(ctx.effect, "Last Debug Info", "Error: " + r.error);
        return;
    }
    setStringParam(ctx.effect, "Last Debug Info", "Response " + std::to_string(r.statusCode) + ": " + truncate(r.body, 400));
    if (r.statusCode != 200) {
        httpSessionClose(http);
        std::string msg = "API error " + std::to_string(r.statusCode) + " — " + truncate(r.body);
        updateStatus(ctx.effect, msg);
        setStringParam(ctx.effect, "Status Messages", msg);
        return;
    }
    std::string taskId = jsonGetString(r.body, "task_id");
    if (taskId.empty()) {
        httpSessionClose(http);
        std::string msg = "API did not return task_id. " + truncate(r.body);
        updateStatus(ctx.effect, msg);
        setStringParam(ctx.effect, "Status Messages", msg);
        setStringParam(ctx.effect, "Last Debug Info", "Response body: " + truncate(r.body, 500));
        return;
    }
    g_lastTaskId = taskId;
    std::string statusEp = std::string(API_V1) + "/status/" + taskId + "?cache_control=no-cache";
    updateStatus(ctx.effect, "Task " + taskId + " started. Polling status...");
    setStringParam(ctx.effect, "Status Messages", "Task " + taskId + " started. Polling " + statusEp + " every 5s...");
    setStringParam(ctx.effect, "Last Debug Info", "Response 200. Task " + taskId + " — polling " + statusEp + " every 5s.");

    const int maxAttempts = 600;
    const int intervalMs  = 5000;
    std::string status = "unknown";
    for (int attempt = 0; attempt < maxAttempts; ++attempt) {
        Sleep(intervalMs);
        HttpResult sr = httpSessionRequest(http, statusEp, "GET", "", 15000);
        if (!sr.error.empty()) {
            updateStatus(ctx.effect, "Status check failed: " + sr.error);
            setStringParam(ctx.effect, "Last Debug Info", "Status check failed: " + sr.error);
            continue;
        }
        status = jsonGetString(sr.body, "status");
        std::string state = jsonGetString(sr.body, "state");
        std::string msg  = jsonGetString(sr.body, "message");
        std::string pstr = jsonGetString(sr.body, "progress");
        int progress = pstr.empty() ? 0 : atoi(pstr.c_str());
        std::string progStr = "Progress: " + std::to_string(progress) + "%";
        if (!state.empty()) progStr += " | " + state;
        if (!msg.empty())   progStr += " | " + truncate(msg, 80);
        updateStatus(ctx.effect, progStr);
        setStringParam(ctx.effect, "Status Messages", progStr);
        setStringParam(ctx.effect, "Last Debug Info", progStr + " (attempt " + std::to_string(attempt + 1) + ")");

        if (status == "completed") break;
        if (status == "failed") {
            updateStatus(ctx.effect, "Task failed: " + jsonGetString(sr.body, "error"));
            httpSessionClose(http);
            return;
        }
        if (status == "cancelled") {
            updateStatus(ctx.effect, "Task was cancelled.");
            httpSessionClose(http);
            return;
        }
    }
    if (status != "completed") {
        updateStatus(ctx.effect, "Timeout waiting for task completion.");
        httpSessionClose(http);
        return;
    }

    std::string downloadEp = std::string(API_V1) + "/download_all/" + taskId;

    // While generating, keep View Output disabled; we will enable it only after frames are written.
    setButtonEnabled(ctx.effect, "View Output", false);

    // Output path: write frames directly into the user-chosen Output Directory (no extra subfolders).
    std::string outSubdir = ctx.outputDir;
    if (!outSubdir.empty() && outSubdir.back() != '\\' && outSubdir.back() != '/')
        outSubdir += "\\";
    // Ensure the directory exists.
    CreateDirectoryA(outSubdir.c_str(), nullptr);

    // ZIP is downloaded into Output Directory, then extracted into the SAME folder.
    std::string zipPath = outSubdir + taskId + "_masks.zip";
    std::string dlErr;
    DWORD dlTimeout = 300000;
    updateStatus(ctx.effect, "Downloading " + zipPath + "...");
    setStringParam(ctx.effect, "Status Messages", "Downloading " + zipPath + "...");
    int dlCode = httpSessionGetToFile(http, downloadEp, zipPath, dlErr, dlTimeout);
    httpSessionClose(http);
    if (dlCode != 200) {
        updateStatus(ctx.effect, "Download failed: " + dlErr);
        setStringParam(ctx.effect, "Status Messages", "Download failed: " + dlErr);
        return;
    }
    updateStatus(ctx.effect, "Extracting ZIP...");
    std::string psCmd = "powershell -NoProfile -Command \"Expand-Archive -Path '" + zipPath + "' -DestinationPath '" + outSubdir + "' -Force\"";
    int ret = system(psCmd.c_str());
    if (ret == 0) {
        // Optionally delete the ZIP so only frames remain in the folder.
        DeleteFileA(zipPath.c_str());
        updateStatus(ctx.effect, "Done. Output: " + outSubdir);
        setStringParam(ctx.effect, "Status Messages", "Done. Output: " + outSubdir);
        // Frames are now present; allow user to click View Output.
        setButtonEnabled(ctx.effect, "View Output", true);
    } else {
        updateStatus(ctx.effect, "Downloaded to " + zipPath + " (extract manually if needed).");
        setStringParam(ctx.effect, "Status Messages", "Downloaded to " + zipPath + " (extract manually if needed).");
    }
}

static void threadCancel(TaskContext ctx)
{
    if (g_lastTaskId.empty()) {
        updateStatus(ctx.effect, "No task ID. Start a Generate first.");
        return;
    }
    std::string ep = std::string(API_V1) + "/tasks/" + g_lastTaskId;
    updateStatus(ctx.effect, "Cancelling task " + g_lastTaskId + "...");
    ParsedUrl url = parseUrl(ctx.apiUrl);
    std::wstring wEp(ep.begin(), ep.end());
    std::wstring fullPath = url.path;
    if (!fullPath.empty() && fullPath.back() == L'/') fullPath.pop_back();
    fullPath += wEp;

    HINTERNET hSession = WinHttpOpen(L"MyTestOFX/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!hSession) { updateStatus(ctx.effect, "Error: WinHttpOpen failed."); return; }
    HINTERNET hConnect = WinHttpConnect(hSession, url.host.c_str(), url.port, 0);
    if (!hConnect) { WinHttpCloseHandle(hSession); updateStatus(ctx.effect, "Error: WinHttpConnect failed."); return; }
    DWORD flags = url.isHttps ? WINHTTP_FLAG_SECURE : 0;
    HINTERNET hReq = WinHttpOpenRequest(hConnect, L"DELETE", fullPath.c_str(), nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
    if (!hReq) { WinHttpCloseHandle(hConnect); WinHttpCloseHandle(hSession); updateStatus(ctx.effect, "Error: WinHttpOpenRequest failed."); return; }
    if (WinHttpSendRequest(hReq, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) && WinHttpReceiveResponse(hReq, nullptr)) {
        DWORD statusCode = 0, sz = sizeof(DWORD);
        WinHttpQueryHeaders(hReq, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &sz, WINHTTP_NO_HEADER_INDEX);
        updateStatus(ctx.effect, "Cancel sent. HTTP " + std::to_string((int)statusCode));
    } else {
        updateStatus(ctx.effect, "Cancel request failed.");
    }
    WinHttpCloseHandle(hReq);
    WinHttpCloseHandle(hConnect);
    WinHttpCloseHandle(hSession);
}

// Check if "reverse_tracking" is true in JSON
static bool jsonGetReverseTracking(const std::string &json)
{
    size_t pos = json.find("\"reverse_tracking\"");
    if (pos == std::string::npos) return false;
    size_t colon = json.find(':', pos);
    if (colon == std::string::npos) return false;
    size_t t = json.find("true", colon);
    size_t f = json.find("false", colon);
    if (t != std::string::npos && (f == std::string::npos || t < f)) return true;
    return false;
}

// Auto-detect api_plugin folder (for BBox drawer). Check env, then common paths.
static std::string getApiPluginFolder()
{
    const char *env = getenv("SILHOUETTE_API_PLUGIN_PATH");
    if (env && env[0]) {
        std::string p = env;
        while (!p.empty() && (p.back() == '\\' || p.back() == '/')) p.pop_back();
        std::string helper = p + "\\bbox_ofx_helper.py";
        if (GetFileAttributesA(helper.c_str()) != INVALID_FILE_ATTRIBUTES)
            return p;
    }
    char userProfile[MAX_PATH] = {};
    if (GetEnvironmentVariableA("USERPROFILE", userProfile, MAX_PATH) == 0)
        return "";
    std::string base = userProfile;
    const char *subs[] = { "\\Desktop\\silhouette 2025\\api_plugin", "\\Desktop\\silhouette 2025\\api_plugin\\",
                           "\\Documents\\silhouette 2025\\api_plugin", "\\Documents\\silhouette 2025\\api_plugin\\" };
    for (const char *sub : subs) {
        std::string p = base + sub;
        while (p.size() > 1 && (p.back() == '\\' || p.back() == '/')) p.pop_back();
        std::string helper = p + "\\bbox_ofx_helper.py";
        if (GetFileAttributesA(helper.c_str()) != INVALID_FILE_ATTRIBUTES)
            return p;
    }
    return "";
}

// Get first or last EXR file in folder (match api_plugin: reverse -> last, else first)
static std::string getFirstOrLastExrInFolder(const std::string &folderPath, bool reverse)
{
    std::string pattern = folderPath;
    if (!pattern.empty() && pattern.back() != '\\') pattern += "\\";
    pattern += "*.exr";
    std::wstring wpattern(pattern.begin(), pattern.end());
    WIN32_FIND_DATAW fd = {};
    HANDLE h = FindFirstFileW(wpattern.c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE) return "";
    std::vector<std::string> names;
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
        std::wstring wname(fd.cFileName);
        int n = WideCharToMultiByte(CP_UTF8, 0, wname.c_str(), (int)wname.size(), nullptr, 0, nullptr, nullptr);
        std::string name(n, '\0');
        if (n > 0) WideCharToMultiByte(CP_UTF8, 0, wname.c_str(), (int)wname.size(), &name[0], n, nullptr, nullptr);
        names.push_back(name);
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    if (names.empty()) return "";
    std::sort(names.begin(), names.end());
    std::string chosen = reverse ? names.back() : names.front();
    std::string result = folderPath;
    if (!result.empty() && result.back() != '\\') result += "\\";
    result += chosen;
    return result;
}

// Resolve EXR path from template (e.g. path\\shot_%04d.exr + frame 1001 -> path\\shot_1001.exr)
static std::string resolveFramePath(const std::string &templatePath, int frame)
{
    std::string t = templatePath;
    size_t pos = t.find("%0");
    if (pos == std::string::npos) return t;
    size_t i = pos + 2;
    int pad = 0;
    while (i < t.size() && t[i] >= '0' && t[i] <= '9') { pad = pad * 10 + (t[i] - '0'); ++i; }
    if (i >= t.size() || t[i] != 'd') return t;
    if (pad <= 0 || pad > 10) pad = 4;
    char buf[16];
    sprintf_s(buf, "%%0%dd", pad);
    char frameStr[16];
    sprintf_s(frameStr, buf, frame);
    return t.substr(0, pos) + frameStr + t.substr(i + 1);
}

// Append one prompt to Prompts List JSON (same format as api_plugin sam_plugin.py)
static std::string promptsListAppend(const std::string &current, int frameIndex, int objectId,
                                      int bboxX1, int bboxY1, int bboxX2, int bboxY2,
                                      const std::string &textPrompt, bool reverseTracking)
{
    std::string arr = jsonGetPromptsArray(current);
    bool hasBbox = (bboxX2 > bboxX1 && bboxY2 > bboxY1);
    std::ostringstream entry;
    entry << "{\"frame_index\":" << frameIndex << ",\"object_id\":" << objectId;
    if (hasBbox)
        entry << ",\"bbox\":[" << bboxX1 << "," << bboxY1 << "," << bboxX2 << "," << bboxY2 << "]";
    else
        entry << ",\"bbox\":null";
    entry << ",\"points_positive\":[],\"points_negative\":[]";
    if (!textPrompt.empty())
        entry << ",\"text_prompt\":\"" << jsonEscape(textPrompt) << "\"";
    entry << "}";
    std::string newEntry = entry.str();
    const char *rt = reverseTracking ? "true" : "false";
    if (arr.empty() || arr == "[]") {
        return std::string("{\"reverse_tracking\":") + rt + ",\"prompts\":[" + newEntry + "]}";
    }
    size_t lastBrace = arr.rfind('}');
    if (lastBrace != std::string::npos) {
        std::string before = arr.substr(0, lastBrace + 1);
        std::string after = arr.substr(lastBrace + 1);
        return std::string("{\"reverse_tracking\":") + rt + ",\"prompts\":" + before + "," + newEntry + after + "}";
    }
    return std::string("{\"reverse_tracking\":") + rt + ",\"prompts\":[" + newEntry + "]}";
}

// Append one prompt with bbox + points + input_path + matanyone (from BBox drawer; matches backend format)
static std::string promptsListAppendWithPoints(const std::string &current, int frameIndex, int objectId,
                                                const std::string &bboxJson,  // "[x1,y1,x2,y2]" or "null"
                                                const std::string &pointsPositiveJson,  // "[[x,y],...]"
                                                const std::string &pointsNegativeJson,
                                                const std::string &textPrompt, bool reverseTracking,
                                                const std::string &inputPath, int erode, int dilate, int maxSize)
{
    std::string arr = jsonGetPromptsArray(current);
    std::ostringstream entry;
    entry << "{\"frame_index\":" << frameIndex << ",\"object_id\":" << objectId;
    entry << ",\"bbox\":" << (bboxJson.empty() ? "null" : bboxJson);
    entry << ",\"points_positive\":" << (pointsPositiveJson.empty() ? "[]" : pointsPositiveJson);
    entry << ",\"points_negative\":" << (pointsNegativeJson.empty() ? "[]" : pointsNegativeJson);
    entry << ",\"text_prompt\":\"" << jsonEscape(textPrompt) << "\"";
    if (!inputPath.empty())
        entry << ",\"input_path\":\"" << jsonEscape(inputPath) << "\"";
    entry << ",\"matanyone_r_erode\":" << erode;
    entry << ",\"matanyone_r_dilate\":" << dilate;
    entry << ",\"matanyone_max_size\":" << maxSize;
    entry << "}";
    std::string newEntry = entry.str();
    const char *rt = reverseTracking ? "true" : "false";
    if (arr.empty() || arr == "[]")
        return std::string("{\"reverse_tracking\":") + rt + ",\"prompts\":[" + newEntry + "]}";
    size_t lastBrace = arr.rfind('}');
    if (lastBrace != std::string::npos) {
        std::string before = arr.substr(0, lastBrace + 1);
        std::string after = arr.substr(lastBrace + 1);
        return std::string("{\"reverse_tracking\":") + rt + ",\"prompts\":" + before + "," + newEntry + after + "}";
    }
    return std::string("{\"reverse_tracking\":") + rt + ",\"prompts\":[" + newEntry + "]}";
}

static void threadCreateSelection(TaskContext ctx)
{
    // Frame index and which EXR to show: reverse OFF -> first frame, reverse ON -> last frame (match api_plugin)
    int frameIdx = ctx.reverseTracking ? ctx.endFrame : ctx.startFrame;
    bool rt = jsonGetReverseTracking(ctx.promptsList) || (ctx.reverseTracking != 0);

    // Resolve actual EXR path: folder -> first/last EXR; template % -> frame; else as-is (match api_plugin _create_selection)
    std::string exrPath = ctx.filePath;
    if (exrPath.empty()) {
        updateStatus(ctx.effect, "Error: Folder (Input A) is empty.");
        return;
    }
    DWORD attrs = GetFileAttributesA(exrPath.c_str());
    if (attrs != INVALID_FILE_ATTRIBUTES && (attrs & FILE_ATTRIBUTE_DIRECTORY)) {
        exrPath = getFirstOrLastExrInFolder(ctx.filePath, ctx.reverseTracking != 0);
        if (exrPath.empty()) {
            updateStatus(ctx.effect, "Error: No .exr files found in the selected folder.");
            return;
        }
    } else if (exrPath.find('%') != std::string::npos) {
        exrPath = resolveFramePath(ctx.filePath, frameIdx);
    }
    if (GetFileAttributesA(exrPath.c_str()) == INVALID_FILE_ATTRIBUTES) {
        updateStatus(ctx.effect, "Error: EXR file not found: " + exrPath);
        return;
    }

    std::string apiPluginFolder = getApiPluginFolder();
    if (!apiPluginFolder.empty()) {
        // Launch api_plugin BBox drawer (same as 5.1): OpenCV window to draw bbox; bbox updates in JSON only
        updateStatus(ctx.effect, "Opening bounding box... Reverse OFF = first frame, ON = last frame. Draw then press q.");
        char tempPath[MAX_PATH] = {};
        if (GetTempPathA(MAX_PATH, tempPath) == 0) {
            updateStatus(ctx.effect, "Error: could not get temp path.");
            return;
        }
        // Unique output file per run so we never read a stale file from another instance or previous run
        std::string outPath = tempPath;
        outPath += "ofx_bbox_";
        outPath += std::to_string(GetCurrentProcessId());
        outPath += "_";
        outPath += std::to_string(GetTickCount64());
        outPath += ".json";
        std::string errPathBase = tempPath;
        errPathBase += "ofx_bbox_stderr";
        std::string helperPath = apiPluginFolder;
        if (!helperPath.empty() && helperPath.back() != '\\') helperPath += "\\";
        helperPath += "bbox_ofx_helper.py";
        std::string batchPath = apiPluginFolder;
        if (!batchPath.empty() && batchPath.back() != '\\') batchPath += "\\";
        batchPath += "run_bbox_ofx.bat";
        auto fileExists = [](const std::string &p) -> bool {
            DWORD a = GetFileAttributesA(p.c_str());
            return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
        };
        auto deleteIfExists = [&](const std::string &p) {
            if (fileExists(p)) DeleteFileA(p.c_str());
        };

        // Prefer batch launcher: clears PYTHONHOME/PYTHONPATH so Silhouette's embedded Python doesn't hijack the child.
        std::vector<std::string> candidates;
        if (fileExists(batchPath))
            candidates.push_back("cmd /c \"" + batchPath + "\"");
        const char *overrideExe = getenv("SILHOUETTE_PYTHON_EXE");
        if (overrideExe && overrideExe[0]) candidates.push_back(std::string("\"") + overrideExe + "\"");
        char userProfile[MAX_PATH] = {};
        if (GetEnvironmentVariableA("USERPROFILE", userProfile, MAX_PATH) != 0) {
            std::string up = userProfile;
            candidates.push_back("\"" + up + "\\AppData\\Local\\Programs\\Python\\Python39\\python.exe\"");
            candidates.push_back("\"" + up + "\\AppData\\Local\\Programs\\Python\\Python310\\python.exe\"");
            candidates.push_back("\"" + up + "\\AppData\\Local\\Programs\\Python\\Python311\\python.exe\"");
            candidates.push_back("\"" + up + "\\AppData\\Local\\Programs\\Python\\Python312\\python.exe\"");
        }
        candidates.push_back("py -3");
        candidates.push_back("py");
        candidates.push_back("python");

        DWORD exitCode = 0;
        std::string lastFailure;
        bool ranOk = false;
        for (size_t ci = 0; ci < candidates.size(); ++ci) {
            // Fresh files per attempt
            deleteIfExists(outPath);
            std::string errPath = errPathBase + "_" + std::to_string((int)ci) + ".txt";
            deleteIfExists(errPath);

            // Batch launcher gets exr + out only; Python candidates get -E and helper path.
            bool useBatch = (candidates[ci].find("run_bbox_ofx.bat") != std::string::npos);

            // When using the batch, do NOT redirect stdout/stderr: bbox_plugin spawns exr_preview_helper via
            // subprocess.check_output() and must read its stdout. If we redirect the parent to a file, the
            // subprocess can inherit a broken or shared handle and EXR loading fails with "Could not load EXR".
            STARTUPINFOA si = { sizeof(si) };
            HANDLE hStdin = INVALID_HANDLE_VALUE, hErrFile = INVALID_HANDLE_VALUE;
            if (!useBatch) {
                SECURITY_ATTRIBUTES sa = { sizeof(sa), nullptr, TRUE };
                hErrFile = CreateFileA(errPath.c_str(), GENERIC_WRITE, FILE_SHARE_READ, &sa, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
                hStdin = CreateFileA("NUL", GENERIC_READ, 0, &sa, OPEN_EXISTING, 0, nullptr);
                if (hErrFile != INVALID_HANDLE_VALUE && hStdin != INVALID_HANDLE_VALUE) {
                    si.dwFlags    = STARTF_USESTDHANDLES;
                    si.hStdInput  = hStdin;
                    si.hStdOutput = hErrFile;
                    si.hStdError  = hErrFile;
                }
            }
            std::string cmdLine = useBatch
                ? (candidates[ci] + " \"" + exrPath + "\" \"" + outPath + "\"")
                : (candidates[ci] + " -E \"" + helperPath + "\" \"" + exrPath + "\" \"" + outPath + "\"");
            std::vector<char> cmdBuf(cmdLine.begin(), cmdLine.end());
            cmdBuf.push_back('\0');
            PROCESS_INFORMATION pi = { 0 };
            // Do NOT use CREATE_NO_WINDOW: the child must run on the interactive desktop so the OpenCV BBox window can open.
            BOOL started = CreateProcessA(nullptr, cmdBuf.data(), nullptr, nullptr, TRUE, 0, nullptr,
                                          apiPluginFolder.c_str(), &si, &pi);
            if (hStdin != INVALID_HANDLE_VALUE) CloseHandle(hStdin);
            if (hErrFile != INVALID_HANDLE_VALUE) CloseHandle(hErrFile);
            if (!started) {
                continue;
            }

            WaitForSingleObject(pi.hProcess, 600000);  // 10 min
            exitCode = 0;
            GetExitCodeProcess(pi.hProcess, &exitCode);
            CloseHandle(pi.hProcess);
            CloseHandle(pi.hThread);

            // Brief delay so the helper's fsync'd write is visible to our read (filesystem sync)
            Sleep(100);

            // If helper wrote JSON, check if it is a success or an error we can recover from by trying a different Python.
            if (fileExists(outPath)) {
                std::string jsonSnippet;
                HANDLE h = CreateFileA(outPath.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
                if (h != INVALID_HANDLE_VALUE) {
                    DWORD size = GetFileSize(h, nullptr);
                    if (size > 0 && size < 16384) {
                        jsonSnippet.resize(size);
                        DWORD read = 0;
                        ReadFile(h, &jsonSnippet[0], size, &read, nullptr);
                    }
                    CloseHandle(h);
                }

                std::string errMsg = jsonGetString(jsonSnippet, "error");
                if (!errMsg.empty()) {
                    // Recoverable environment errors: try the next Python candidate (common when one Python lacks cv2/OpenEXR).
                    if (errMsg.find("OpenCV") != std::string::npos ||
                        errMsg.find("cv2") != std::string::npos ||
                        errMsg.find("Could not load EXR") != std::string::npos ||
                        errMsg.find("Import failed") != std::string::npos) {
                        lastFailure = "BBox: " + errMsg + " (python: " + candidates[ci] + ")";
                        continue;
                    }
                    // Non-recoverable error for this frame: accept and show it.
                    ranOk = true;
                    break;
                }

                ranOk = true;
                break;
            }

            // No JSON output → read stderr (best effort) and keep trying.
            std::string msg = "BBox helper did not write output. Python exited with code " + std::to_string((int)exitCode) + ".";
            HANDLE hErr = CreateFileA(errPath.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
            if (hErr != INVALID_HANDLE_VALUE) {
                DWORD errSize = GetFileSize(hErr, nullptr);
                if (errSize > 0 && errSize < 8192) {
                    std::string errText(errSize, '\0');
                    DWORD read = 0;
                    if (ReadFile(hErr, &errText[0], errSize, &read, nullptr) && read > 0) {
                        while (!errText.empty() && (errText.back() == '\0' || errText.back() == '\r' || errText.back() == '\n')) errText.pop_back();
                        for (char &c : errText) if (c == '\0') c = ' ';
                        if (!errText.empty()) msg += " Python stderr: " + errText;
                    }
                }
                CloseHandle(hErr);
            }
            msg += " (python: " + candidates[ci] + ")";
            if (msg.size() > 600) msg = msg.substr(0, 597) + "...";
            lastFailure = msg;
        }

        if (!ranOk) {
            if (lastFailure.empty())
                lastFailure = "Error: could not start Python. Set SILHOUETTE_PYTHON_EXE to a python.exe that has opencv-python installed.";
            updateStatus(ctx.effect, lastFailure);
            setStringParam(ctx.effect, "Last Debug Info", lastFailure);
            return;
        }
        std::string content;
        {  // read output file
            HANDLE h = CreateFileA(outPath.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
            if (h == INVALID_HANDLE_VALUE) {
                std::string msg = "BBox helper output missing even though it ran. Check permissions and temp folder.";
                updateStatus(ctx.effect, msg);
                setStringParam(ctx.effect, "Last Debug Info", msg);
                return;
            }
            DWORD size = GetFileSize(h, nullptr);
            if (size > 0 && size < 1024 * 1024) {
                content.resize(size);
                DWORD read = 0;
                ReadFile(h, &content[0], size, &read, nullptr);
            }
            CloseHandle(h);
        }
        std::string err = jsonGetString(content, "error");
        if (!err.empty()) {
            updateStatus(ctx.effect, "BBox: " + err);
            setStringParam(ctx.effect, "Last Debug Info", "BBox: " + err);
            return;
        }
        std::string boxesArr = jsonGetArray(content, "boxes");
        std::string ptsP = jsonGetArray(content, "points_positive");
        std::string ptsN = jsonGetArray(content, "points_negative");
        std::vector<std::string> boxes;
        jsonSplitBoxes(boxesArr, boxes);
        // Re-read current Prompts List from host so we merge into latest (not snapshot at button click).
        std::string currentList = getPromptsListFromEffect(ctx.effect);
        if (currentList.empty()) currentList = "{\"reverse_tracking\":false,\"prompts\":[]}";
        int nextId = jsonCountPrompts(currentList) + 1;
        if (!boxes.empty()) {
            for (size_t b = 0; b < boxes.size(); ++b) {
                currentList = promptsListAppendWithPoints(currentList, frameIdx, nextId, boxes[b], ptsP, ptsN, ctx.textPrompt, rt, exrPath, ctx.erode, ctx.dilate, ctx.maxSize);
                nextId++;
            }
            g_pendingPromptsListUpdate[ctx.effect] = currentList;
            g_promptsListCache[ctx.effect] = currentList;
            setStringParam(ctx.effect, "Prompts List", currentList);
            updateStatus(ctx.effect, "Added " + std::to_string((int)boxes.size()) + " bbox(es) to prompts.");
            setStringParam(ctx.effect, "Last Debug Info", "");
        } else if (jsonArrayHasElements(ptsP) || jsonArrayHasElements(ptsN)) {
            currentList = promptsListAppendWithPoints(currentList, frameIdx, nextId, "null", ptsP, ptsN, ctx.textPrompt, rt, exrPath, ctx.erode, ctx.dilate, ctx.maxSize);
            g_pendingPromptsListUpdate[ctx.effect] = currentList;
            g_promptsListCache[ctx.effect] = currentList;
            setStringParam(ctx.effect, "Prompts List", currentList);
            updateStatus(ctx.effect, "Added points-only prompt.");
            setStringParam(ctx.effect, "Last Debug Info", "");
        } else {
            updateStatus(ctx.effect, "No bounding boxes or points drawn.");
            setStringParam(
                ctx.effect,
                "Last Debug Info",
                "BBox helper returned no boxes/points. bytes=" + std::to_string((int)content.size()) +
                    " raw=" + truncate(content, 400) +
                    " boxes=" + boxesArr + " ptsP=" + ptsP + " ptsN=" + ptsN
            );
        }
        return;
    }

    updateStatus(ctx.effect, "api_plugin not found. Set env SILHOUETTE_API_PLUGIN_PATH to api_plugin folder, or place api_plugin in Desktop\\silhouette 2025\\api_plugin.");
    setStringParam(ctx.effect, "Last Debug Info", "api_plugin not found.");
}

static void threadCreateTextPrompt(TaskContext ctx)
{
    // Re-read current Prompts List from host so we append to latest (not snapshot at button click).
    std::string currentList = getPromptsListFromEffect(ctx.effect);
    if (currentList.empty()) currentList = "{\"reverse_tracking\":false,\"prompts\":[]}";
    int frameIdx = ctx.startFrame;
    int nextId = jsonCountPrompts(currentList) + 1;
    bool rt = jsonGetReverseTracking(currentList);
    std::string newList = promptsListAppend(currentList, frameIdx, nextId, 0, 0, 0, 0, ctx.textPrompt, rt);
    g_pendingPromptsListUpdate[ctx.effect] = newList;
    g_promptsListCache[ctx.effect] = newList;
    setStringParam(ctx.effect, "Prompts List", newList);
    updateStatus(ctx.effect, "Added text prompt: " + truncate(ctx.textPrompt, 60));
}

static void threadClearSelections(TaskContext ctx)
{
    std::string emptyList = "{\"reverse_tracking\":false,\"prompts\":[]}";
    g_pendingPromptsListUpdate[ctx.effect] = emptyList;
    g_promptsListCache[ctx.effect] = emptyList;
    setStringParam(ctx.effect, "Prompts List", emptyList);
    updateStatus(ctx.effect, "Cleared all prompts.");
}

// Apply any pending Prompts List update from a background thread (Create Selection / etc.) on the main thread.
// Must be called from main thread only so the host accepts the param change and persists it to the project.
static void applyPendingPromptsListUpdate(OfxImageEffectHandle effect)
{
    auto it = g_pendingPromptsListUpdate.find(effect);
    if (it == g_pendingPromptsListUpdate.end()) return;
    setStringParam(effect, "Prompts List", it->second);
    g_pendingPromptsListUpdate.erase(it);
}

static void applyPendingDebugInfoUpdate(OfxImageEffectHandle effect)
{
    auto it = g_pendingDebugInfoUpdate.find(effect);
    if (it == g_pendingDebugInfoUpdate.end()) return;
    setStringParam(effect, "Last Debug Info", it->second);
    g_pendingDebugInfoUpdate.erase(it);
}

// ---------------------------------------------------------------------------
// Instance-changed handler — dispatches button presses to background threads
// ---------------------------------------------------------------------------
static OfxStatus onInstanceChanged(OfxImageEffectHandle effect,
                                    OfxPropertySetHandle inArgs)
{
    Suites s = fetchSuites();
    if (!s.prop || !s.ie || !s.params) return kOfxStatOK;

    // Apply any Prompts List update that was deferred from a background thread (Create Selection, etc.)
    applyPendingPromptsListUpdate(effect);
    applyPendingDebugInfoUpdate(effect);

    // Only react to user-initiated changes (not time changes / animation)
    char *reason = nullptr;
    s.prop->propGetString(inArgs, kOfxPropChangeReason, 0, &reason);
    if (reason && std::strcmp(reason, kOfxChangeTime) == 0)
        return kOfxStatOK;

    char *paramName = nullptr;
    s.prop->propGetString(inArgs, kOfxPropName, 0, &paramName);
    if (!paramName) return kOfxStatOK;

    // Capture all parameter values on the host thread before handing off
    TaskContext ctx = captureContext(effect, s);

    // Fast actions on host thread so UI updates immediately; long actions stay async.
    if      (std::strcmp(paramName, "Check Server")        == 0) syncCheckServer(ctx);
    else if (std::strcmp(paramName, "Set")                 == 0) threadSet(ctx);
    else if (std::strcmp(paramName, "Browse")               == 0) syncBrowseFolder(ctx);
    else if (std::strcmp(paramName, "Browse Output")        == 0) syncBrowseOutputFolder(ctx);
    else if (std::strcmp(paramName, "Update Path")         == 0) syncUpdatePathFromInput(ctx);
    else if (std::strcmp(paramName, "Generate")            == 0) std::thread(threadGenerate,          ctx).detach();
    else if (std::strcmp(paramName, "Cancel Task")         == 0) std::thread(threadCancel,            ctx).detach();
    else if (std::strcmp(paramName, "Create Selection")    == 0) std::thread(threadCreateSelection,   ctx).detach();
    else if (std::strcmp(paramName, "Create Text Prompt")  == 0) std::thread(threadCreateTextPrompt,  ctx).detach();
    else if (std::strcmp(paramName, "Clear AI Selections") == 0) std::thread(threadClearSelections,   ctx).detach();
    else if (std::strcmp(paramName, "Refresh Status")     == 0) {
        auto it = g_statusMessageCache.find(effect);
        if (it != g_statusMessageCache.end() && !it->second.empty())
            setStringParam(effect, "Status Messages", it->second);
        auto it2 = g_debugInfoCache.find(effect);
        if (it2 != g_debugInfoCache.end() && !it2->second.empty())
            setStringParam(effect, "Last Debug Info", it2->second);
    }
    else if (std::strcmp(paramName, "View Output")        == 0) syncViewOutput(ctx);
    else if (std::strcmp(paramName, "Clear Status")        == 0) { setStringParam(effect, "Status Messages", ""); g_statusMessageCache[effect] = ""; updateStatus(effect, "Idle - Ready to process"); }

    return kOfxStatOK;
}

// ---------------------------------------------------------------------------
// Forward declarations
// ---------------------------------------------------------------------------
static OfxStatus onDescribe(OfxImageEffectHandle effect);
static OfxStatus onDescribeInContext(OfxImageEffectHandle effect,
                                      OfxPropertySetHandle inArgs);

// ---------------------------------------------------------------------------
// Plugin main entry point
// ---------------------------------------------------------------------------
static OfxStatus pluginMain(const char *action,
                             const void *handle,
                             OfxPropertySetHandle inArgs,
                             OfxPropertySetHandle outArgs)
{
    if (std::strcmp(action, kOfxActionDescribe) == 0)
        return onDescribe((OfxImageEffectHandle)handle);

    if (std::strcmp(action, kOfxImageEffectActionDescribeInContext) == 0)
        return onDescribeInContext((OfxImageEffectHandle)handle, inArgs);

    if (std::strcmp(action, kOfxActionInstanceChanged) == 0)
        return onInstanceChanged((OfxImageEffectHandle)handle, inArgs);

    return kOfxStatOK;
}

static void setHost(OfxHost *host) { gHost = host; }

// ---------------------------------------------------------------------------
// Describe — register the plugin and its supported capabilities
// ---------------------------------------------------------------------------
static OfxStatus onDescribe(OfxImageEffectHandle effect)
{
    if (!gHost) return kOfxStatErrMissingHostFeature;

    const OfxPropertySuiteV1 *prop =
        (const OfxPropertySuiteV1 *)   gHost->fetchSuite(gHost->host, kOfxPropertySuite,    1);
    const OfxImageEffectSuiteV1 *ie =
        (const OfxImageEffectSuiteV1 *) gHost->fetchSuite(gHost->host, kOfxImageEffectSuite, 1);
    if (!prop || !ie) return kOfxStatErrMissingHostFeature;

    OfxPropertySetHandle props = nullptr;
    ie->getPropertySet(effect, &props);

    prop->propSetString(props, kOfxPropLabel,                           0, "MyTest OFX Plugin");
    prop->propSetString(props, kOfxImageEffectPropSupportedContexts,    0, kOfxImageEffectContextFilter);
    prop->propSetString(props, kOfxImageEffectPropSupportedPixelDepths, 0, kOfxBitDepthByte);
    prop->propSetString(props, kOfxImageEffectPropSupportedPixelDepths, 1, kOfxBitDepthFloat);
    prop->propSetString(props, kOfxImageEffectPropSupportedComponents,  0, kOfxImageComponentRGBA);

    return kOfxStatOK;
}

// ---------------------------------------------------------------------------
// DescribeInContext — define all clips and parameters
// ---------------------------------------------------------------------------
static OfxStatus onDescribeInContext(OfxImageEffectHandle effect,
                                      OfxPropertySetHandle inArgs)
{
    if (!gHost) return kOfxStatErrMissingHostFeature;

    const OfxPropertySuiteV1 *prop =
        (const OfxPropertySuiteV1 *)    gHost->fetchSuite(gHost->host, kOfxPropertySuite,    1);
    const OfxImageEffectSuiteV1 *ie =
        (const OfxImageEffectSuiteV1 *)  gHost->fetchSuite(gHost->host, kOfxImageEffectSuite, 1);
    const OfxParameterSuiteV1 *params =
        (const OfxParameterSuiteV1 *)    gHost->fetchSuite(gHost->host, kOfxParameterSuite,   1);
    if (!prop || !ie || !params) return kOfxStatErrMissingHostFeature;

    char *context = nullptr;
    prop->propGetString(inArgs, kOfxImageEffectPropContext, 0, &context);
    if (!context || std::strcmp(context, kOfxImageEffectContextFilter) != 0)
        return kOfxStatOK;

    // ---- Clips (must be defined before parameters) --------------------------
    OfxPropertySetHandle clipProps = nullptr;
    ie->clipDefine(effect, kOfxImageEffectSimpleSourceClipName, &clipProps);
    ie->clipDefine(effect, kOfxImageEffectOutputClipName,       &clipProps);

    // ---- Parameter set -------------------------------------------------------
    OfxParamSetHandle pset = nullptr;
    ie->getParamSet(effect, &pset);

    OfxPropertySetHandle p = nullptr;

    // Helper: define a group param
    auto grp = [&](const char *name, const char *parent) {
        p = nullptr;
        params->paramDefine(pset, kOfxParamTypeGroup, name, &p);
        if (p) {
            prop->propSetString(p, kOfxPropLabel,       0, name);
            prop->propSetString(p, kOfxParamPropParent, 0, parent);
        }
    };

    // Helper: define any param with label + parent
    auto par = [&](const char *type, const char *name,
                   const char *parent) -> OfxPropertySetHandle {
        p = nullptr;
        params->paramDefine(pset, type, name, &p);
        if (p) {
            prop->propSetString(p, kOfxPropLabel,       0, name);
            prop->propSetString(p, kOfxParamPropParent, 0, parent);
        }
        return p;
    };

    // ---- PAGE — match 5.1 SAM plugin layout (User tab) ------------------------
    OfxPropertySetHandle pageProps = nullptr;
    params->paramDefine(pset, kOfxParamTypePage, "Controls", &pageProps);
    if (!pageProps) return kOfxStatErrMissingHostFeature;
    prop->propSetString(pageProps, kOfxPropLabel, 0, "Controls");

    const char *pageChildren[] = {
        "API Connection", "Input EXR and Frame Range", "Model Configuration",
        "Segmentation Method", "Prompts List Group", "Output"
    };
    for (int i = 0; i < 6; ++i)
        prop->propSetString(pageProps, kOfxParamPropPageChild, i, pageChildren[i]);

    // ---- API Connection (5.1 label) ------------------------------------------
    grp("API Connection", "Controls");
    par(kOfxParamTypeString,     "API Base URL",            "API Connection");
    if (p) prop->propSetString(p, kOfxParamPropDefault,     0, "http://172.17.2.164:8090");
    par(kOfxParamTypePushButton, "Set",                     "API Connection");
    par(kOfxParamTypePushButton, "Check Server",            "API Connection");

    // ---- Input EXR and Frame Range (5.1: Folder + Browse + Update Path + Frame Range) --
    grp("Input EXR and Frame Range", "Controls");
    par(kOfxParamTypeString,     "File Path (Input A)",     "Input EXR and Frame Range");
    if (p) prop->propSetString(p, kOfxPropLabel, 0, "Folder (Input A)");
    par(kOfxParamTypePushButton, "Browse",                  "Input EXR and Frame Range");
    if (p) prop->propSetString(p, kOfxPropLabel, 0, "Browse...");
    par(kOfxParamTypePushButton, "Update Path",             "Input EXR and Frame Range");
    par(kOfxParamTypeInteger,    "Start Frame",             "Input EXR and Frame Range");
    if (p) prop->propSetInt(p, kOfxParamPropDefault, 0, 1001);
    par(kOfxParamTypeInteger,    "End Frame",               "Input EXR and Frame Range");
    if (p) prop->propSetInt(p, kOfxParamPropDefault, 0, 1028);
    par(kOfxParamTypeBoolean,    "Auto Update Frame Range", "Input EXR and Frame Range");

    // ---- Model Configuration (5.1: Model Type = Matanyone only, no dropdown) -
    grp("Model Configuration", "Controls");
    par(kOfxParamTypeString,     "Model Type",              "Model Configuration");
    if (p) {
        prop->propSetString(p, kOfxParamPropDefault, 0, "Matanyone");
        prop->propSetInt(p,    kOfxParamPropEnabled, 0, 0);  // read-only, like 5.1 QLabel
    }
    grp("Matanyone Parameters", "Model Configuration");
    par(kOfxParamTypeInteger,    "Erode",                   "Matanyone Parameters");
    if (p) prop->propSetInt(p, kOfxParamPropDefault, 0, 0);
    par(kOfxParamTypeInteger,    "Dilate",                  "Matanyone Parameters");
    if (p) prop->propSetInt(p, kOfxParamPropDefault, 0, 10);
    par(kOfxParamTypeChoice,     "Max Size",                "Matanyone Parameters");
    if (p) {
        prop->propSetString(p, kOfxParamPropChoiceOption, 0, "1080");
        prop->propSetString(p, kOfxParamPropChoiceOption, 1, "2160");
        prop->propSetString(p, kOfxParamPropChoiceOption, 2, "4096");
    }

    // ---- Segmentation Method (5.1: Alpha Mask dropdown = Auto Segmentation | Manual, then SAM3 Text Prompt) ----
    grp("Segmentation Method", "Controls");
    par(kOfxParamTypeChoice,     "Alpha Mask Method",       "Segmentation Method");
    if (p) {
        prop->propSetString(p, kOfxParamPropChoiceOption, 0, "Auto Segmentation");
        prop->propSetString(p, kOfxParamPropChoiceOption, 1, "Manual");
    }
    par(kOfxParamTypeBoolean,    "Reverse Tracking",        "Segmentation Method");
    par(kOfxParamTypeString,     "SAM3 Text Prompt",        "Segmentation Method");
    if (p) prop->propSetString(p, kOfxParamPropStringMode,  0, kOfxParamStringIsSingleLine);

    // ---- Prompts List (5.1: Create Selection opens frame to draw bbox; values go in JSON only) -
    grp("Prompts List Group", "Controls");
    if (p) prop->propSetString(p, kOfxPropLabel, 0, "Prompts List");
    par(kOfxParamTypePushButton, "Create Selection",        "Prompts List Group");
    par(kOfxParamTypePushButton, "Create Text Prompt",      "Prompts List Group");
    par(kOfxParamTypePushButton, "Clear AI Selections",     "Prompts List Group");
    if (p) prop->propSetString(p, kOfxPropLabel, 0, "Clear All Selections");
    par(kOfxParamTypeString,     "Prompts List",            "Prompts List Group");
    if (p) {
        prop->propSetString(p, kOfxParamPropStringMode,  0, kOfxParamStringIsMultiLine);
        prop->propSetString(p, kOfxParamPropDefault,    0, "{\"reverse_tracking\":false,\"prompts\":[]}");
    }

    // ---- Output (Output Directory, Browse, Generate, Cancel Task, Status, Clear Status) --
    grp("Output", "Controls");
    par(kOfxParamTypeString,     "Output Directory",        "Output");
    par(kOfxParamTypePushButton, "Browse Output",           "Output");
    if (p) prop->propSetString(p, kOfxPropLabel, 0, "Browse...");
    par(kOfxParamTypePushButton, "Generate",                "Output");
    par(kOfxParamTypePushButton, "Cancel Task",             "Output");
    par(kOfxParamTypeString,     "Status Messages",         "Output");
    if (p) {
        prop->propSetString(p, kOfxParamPropStringMode, 0, kOfxParamStringIsMultiLine);
        prop->propSetInt(p,    kOfxParamPropEnabled,    0, 0);
        prop->propSetString(p, kOfxParamPropDefault,    0, "Idle - Ready to process");
    }
    par(kOfxParamTypePushButton, "Refresh Status",           "Output");
    if (p) prop->propSetString(p, kOfxPropLabel, 0, "Refresh Status");
    par(kOfxParamTypePushButton, "Clear Status",             "Output");
    par(kOfxParamTypePushButton, "View Output",              "Output");
    if (p) prop->propSetInt(p, kOfxParamPropEnabled, 0, 0);  // disabled by default; enabled after Generate finishes

    return kOfxStatOK;
}

// ---------------------------------------------------------------------------
// Plugin descriptor and export
// ---------------------------------------------------------------------------
static OfxPlugin plugin = {
    kOfxImageEffectPluginApi, 1,
    "com.example.MyTest",
    1, 0,
    setHost, pluginMain
};

extern "C" {
OfxExport int       OfxGetNumberOfPlugins(void) { return 1; }
OfxExport OfxPlugin *OfxGetPlugin(int n)        { return n == 0 ? &plugin : nullptr; }
}
