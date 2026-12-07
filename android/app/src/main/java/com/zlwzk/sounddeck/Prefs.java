package com.zlwzk.sounddeck;

import android.content.Context;
import android.content.SharedPreferences;

/** 电脑端连接配置持久化：主机 / 端口 / 访问口令。 */
public class Prefs {
    private static final String FILE = "sounddeck_prefs";
    private final SharedPreferences sp;

    public Prefs(Context ctx) {
        sp = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE);
    }

    public String getHost() { return sp.getString("host", ""); }
    public int getPort() { return sp.getInt("port", 17890); }
    public String getToken() { return sp.getString("token", ""); }

    public void save(String host, int port, String token) {
        sp.edit()
                .putString("host", host.trim())
                .putInt("port", port)
                .putString("token", token == null ? "" : token.trim())
                .apply();
    }

    public boolean hasConnection() { return !getHost().isEmpty(); }
}
