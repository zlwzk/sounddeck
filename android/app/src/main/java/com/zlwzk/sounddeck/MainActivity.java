package com.zlwzk.sounddeck;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/** 遥控主界面：WebView 加载电脑端遥控页，复用现有 REST / WebSocket 联动。 */
public class MainActivity extends Activity {

    private WebView web;
    private Prefs prefs;
    private View errPanel;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        prefs = new Prefs(this);
        web = findViewById(R.id.web);
        errPanel = findViewById(R.id.errPanel);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                super.onReceivedError(view, request, error);
                if (request.isForMainFrame()) showError();
            }
        });
        web.setWebChromeClient(new android.webkit.WebChromeClient());

        Button btnDisconnect = findViewById(R.id.btnDisconnect);
        btnDisconnect.setOnClickListener(v -> disconnect());
        findViewById(R.id.btnRetry).setOnClickListener(v -> { errPanel.setVisibility(View.GONE); loadPage(); });

        loadPage();
    }

    private void loadPage() {
        web.clearCache(true);
        String url = String.format("http://%s:%d/remote?token=%s",
                prefs.getHost(), prefs.getPort(), prefs.getToken());
        web.loadUrl(url);
    }

    private void showError() {
        runOnUiThread(() -> errPanel.setVisibility(View.VISIBLE));
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    private void disconnect() {
        prefs.save("", 0, "");
        startActivity(new Intent(this, ConnectActivity.class));
        finish();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
