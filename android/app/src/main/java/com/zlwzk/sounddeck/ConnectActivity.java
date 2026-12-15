package com.zlwzk.sounddeck;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.text.TextUtils;
import android.widget.EditText;
import android.widget.Toast;

import java.net.URI;

/** 首屏：填写 / 粘贴电脑端连接信息，保存后进入遥控 WebView。 */
public class ConnectActivity extends Activity {

    private EditText etHost, etPort, etToken;
    private Prefs prefs;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_connect);

        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        prefs = new Prefs(this);
        etHost = findViewById(R.id.etHost);
        etPort = findViewById(R.id.etPort);
        etToken = findViewById(R.id.etToken);

        etPort.setText(String.valueOf(prefs.getPort()));
        if (!TextUtils.isEmpty(prefs.getHost())) etHost.setText(prefs.getHost());
        if (!TextUtils.isEmpty(prefs.getToken())) etToken.setText(prefs.getToken());

        // 已有保存的连接：直接进入遥控页，不再停留在连接页
        if (prefs.hasConnection()) {
            startActivity(new Intent(this, MainActivity.class));
            finish();
            return;
        }

        findViewById(R.id.btnUsb).setOnClickListener(v -> etHost.setText("127.0.0.1"));
        findViewById(R.id.btnPaste).setOnClickListener(v -> pasteRemoteUrl());
        findViewById(R.id.btnConnect).setOnClickListener(v -> connect());
    }

    private void connect() {
        String host = etHost.getText().toString().trim();
        String portStr = etPort.getText().toString().trim();
        String token = etToken.getText().toString().trim();

        if (TextUtils.isEmpty(host)) {
            Toast.makeText(this, "请填写电脑端主机地址（局域网 IP 或 127.0.0.1）", Toast.LENGTH_LONG).show();
            return;
        }
        int port;
        try {
            port = Integer.parseInt(portStr.isEmpty() ? "17890" : portStr);
        } catch (NumberFormatException e) {
            Toast.makeText(this, "端口号无效", Toast.LENGTH_LONG).show();
            return;
        }

        prefs.save(host, port, token);
        startActivity(new Intent(this, MainActivity.class));
    }

    /** 粘贴电脑端「遥控地址」完整链接，自动解析出主机 / 端口 / 口令回填。 */
    private void pasteRemoteUrl() {
        String clip = "";
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.TIRAMISU) {
            android.content.ClipboardManager cm = (android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cm != null && cm.hasPrimaryClip() && cm.getPrimaryClip() != null) {
                clip = String.valueOf(cm.getPrimaryClip().getItemAt(0).getText());
            }
        } else {
            android.content.ClipboardManager cm = (android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cm != null && cm.hasPrimaryClip() && cm.getPrimaryClip() != null) {
                clip = String.valueOf(cm.getPrimaryClip().getItemAt(0).getText());
            }
        }
        if (TextUtils.isEmpty(clip)) {
            Toast.makeText(this, "剪贴板为空，先在电脑端复制遥控地址", Toast.LENGTH_LONG).show();
            return;
        }
        try {
            URI u = URI.create(clip.trim());
            if (!TextUtils.isEmpty(u.getHost())) etHost.setText(u.getHost());
            if (u.getPort() > 0) etPort.setText(String.valueOf(u.getPort()));
            String query = u.getQuery();
            if (query != null) {
                for (String kv : query.split("&")) {
                    if (kv.startsWith("token=")) etToken.setText(kv.substring(6));
                }
            }
            Toast.makeText(this, "已解析连接信息", Toast.LENGTH_SHORT).show();
        } catch (Exception e) {
            Toast.makeText(this, "链接无法解析，请手动填写", Toast.LENGTH_LONG).show();
        }
    }
}
