/*
 * d3d11probe: prueba minima de Direct3D 11 para verificar el motor de metalrun.
 *
 * 1. Enumera el adaptador DXGI (nombre, vendor, memoria).
 * 2. Crea un dispositivo D3D11 (feature level 11_1 / 11_0).
 * 3. Limpia un render target con un color conocido en la GPU, lo copia a una textura
 *    staging y lee el pixel de vuelta para comprobar que la GPU hizo el trabajo.
 * 4. Mide 2000 clears + readback.
 *
 * Salida: lineas "clave=valor" (las parsea `metalrun engine probe`).
 * Codigo de salida: 0 = OK; >0 = etapa que fallo.
 *
 * Compilar: x86_64-w64-mingw32-gcc -O2 -s -o d3d11probe.exe d3d11probe.c -ld3d11 -ldxgi -ldxguid
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11.h>
#include <dxgi.h>
#include <stdio.h>

#define W 256
#define H 256
#define ITERATIONS 2000

static void print_wide(const char *key, const WCHAR *value) {
    char buf[512];
    int n = WideCharToMultiByte(CP_UTF8, 0, value, -1, buf, sizeof(buf), NULL, NULL);
    printf("%s=%s\n", key, n > 0 ? buf : "?");
}

static int fail(const char *stage, HRESULT hr, int code) {
    printf("result=FAIL\nstage=%s\nhresult=0x%08lx\n", stage, (unsigned long)hr);
    fflush(stdout);
    return code;
}

static const char *level_name(D3D_FEATURE_LEVEL fl) {
    switch (fl) {
    case D3D_FEATURE_LEVEL_11_1: return "11_1";
    case D3D_FEATURE_LEVEL_11_0: return "11_0";
    case D3D_FEATURE_LEVEL_10_1: return "10_1";
    case D3D_FEATURE_LEVEL_10_0: return "10_0";
    default: return "otro";
    }
}

static double now_ms(void) {
    LARGE_INTEGER f, c;
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * 1000.0 / (double)f.QuadPart;
}

/* Lee el pixel (0,0) de `rt` copiandolo a `staging`. Devuelve 0 si pudo mapear. */
static int read_pixel(ID3D11DeviceContext *ctx, ID3D11Texture2D *rt, ID3D11Texture2D *staging, BYTE out[4]) {
    D3D11_MAPPED_SUBRESOURCE map;
    ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)staging, (ID3D11Resource *)rt);
    if (FAILED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &map)))
        return 1;
    memcpy(out, map.pData, 4);
    ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)staging, 0);
    return 0;
}

int main(void) {
    HRESULT hr;
    IDXGIFactory1 *factory = NULL;
    IDXGIAdapter1 *adapter = NULL;
    DXGI_ADAPTER_DESC1 desc;
    ID3D11Device *dev = NULL;
    ID3D11DeviceContext *ctx = NULL;
    D3D_FEATURE_LEVEL got;
    const D3D_FEATURE_LEVEL want[] = {D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0};
    D3D11_TEXTURE2D_DESC td;
    ID3D11Texture2D *rt = NULL, *staging = NULL;
    ID3D11RenderTargetView *rtv = NULL;
    const float color[4] = {0.25f, 0.5f, 0.75f, 1.0f};
    BYTE px[4];
    double t0, t1;
    int i;

    setvbuf(stdout, NULL, _IONBF, 0);
    printf("probe=d3d11probe 1\n");

    hr = CreateDXGIFactory1(&IID_IDXGIFactory1, (void **)&factory);
    if (FAILED(hr)) return fail("CreateDXGIFactory1", hr, 1);
    hr = IDXGIFactory1_EnumAdapters1(factory, 0, &adapter);
    if (FAILED(hr)) return fail("EnumAdapters1", hr, 2);
    hr = IDXGIAdapter1_GetDesc1(adapter, &desc);
    if (FAILED(hr)) return fail("GetDesc1", hr, 3);
    print_wide("adapter", desc.Description);
    printf("vendor=0x%04x\ndevice=0x%04x\n", desc.VendorId, desc.DeviceId);
    printf("vram_mb=%llu\nshared_mb=%llu\n",
           (unsigned long long)(desc.DedicatedVideoMemory >> 20),
           (unsigned long long)(desc.SharedSystemMemory >> 20));

    hr = D3D11CreateDevice((IDXGIAdapter *)adapter, D3D_DRIVER_TYPE_UNKNOWN, NULL, 0, want,
                           sizeof(want) / sizeof(want[0]), D3D11_SDK_VERSION, &dev, &got, &ctx);
    if (FAILED(hr)) return fail("D3D11CreateDevice", hr, 4);
    printf("feature_level=%s\n", level_name(got));

    ZeroMemory(&td, sizeof(td));
    td.Width = W;
    td.Height = H;
    td.MipLevels = 1;
    td.ArraySize = 1;
    td.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    td.SampleDesc.Count = 1;
    td.Usage = D3D11_USAGE_DEFAULT;
    td.BindFlags = D3D11_BIND_RENDER_TARGET;
    hr = ID3D11Device_CreateTexture2D(dev, &td, NULL, &rt);
    if (FAILED(hr)) return fail("CreateTexture2D(rt)", hr, 5);

    td.Usage = D3D11_USAGE_STAGING;
    td.BindFlags = 0;
    td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    hr = ID3D11Device_CreateTexture2D(dev, &td, NULL, &staging);
    if (FAILED(hr)) return fail("CreateTexture2D(staging)", hr, 6);

    hr = ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)rt, NULL, &rtv);
    if (FAILED(hr)) return fail("CreateRenderTargetView", hr, 7);

    ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, color);
    if (read_pixel(ctx, rt, staging, px)) return fail("Map", E_FAIL, 8);
    printf("pixel=%u,%u,%u,%u\n", px[0], px[1], px[2], px[3]);
    /* 0.25/0.5/0.75 en UNORM8 -> ~64/128/191; se tolera +-2 por redondeo. */
    if (abs(px[0] - 64) > 2 || abs(px[1] - 128) > 2 || abs(px[2] - 191) > 2 || px[3] != 255)
        return fail("pixel_mismatch", E_FAIL, 9);

    t0 = now_ms();
    for (i = 0; i < ITERATIONS; i++) {
        float c[4] = {(float)(i % 256) / 255.0f, 0.0f, 0.0f, 1.0f};
        ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, c);
    }
    if (read_pixel(ctx, rt, staging, px)) return fail("Map(bench)", E_FAIL, 10);
    t1 = now_ms();
    printf("bench_clears=%d\nbench_ms=%.2f\n", ITERATIONS, t1 - t0);

    ID3D11RenderTargetView_Release(rtv);
    ID3D11Texture2D_Release(staging);
    ID3D11Texture2D_Release(rt);
    ID3D11DeviceContext_Release(ctx);
    ID3D11Device_Release(dev);
    IDXGIAdapter1_Release(adapter);
    IDXGIFactory1_Release(factory);

    printf("result=OK\n");
    return 0;
}
