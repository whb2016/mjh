package com.uuzu.ane.function;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import com.adobe.fre.FREContext;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.regex.Pattern;

/**
 * Local account login/registration, replacing the 360 SDK login UI.
 * Shows a native dialog (username + password, 登录/注册).  The account is
 * verified against the private server's login.php (action=login/register),
 * credentials are remembered in SharedPreferences for silent login, and on
 * success the FREContext receives the usual "login_result" status event with
 * authorizationCode = "acct:<user>:<pass>" which the game's 360 proxy passes
 * back to login.php to obtain the game token.
 */
public class LocalAuth {
    private static final String TAG = "mj_auth";
    private static final String BASE_URL = "http://192.168.5.40:30000";
    private static final String PREFS = "mj_auth";
    private static final String KEY_USER = "username";
    private static final String KEY_PASS = "password";
    private static final int TIMEOUT_MS = 5000;
    private static final Pattern USER_RE = Pattern.compile("^[A-Za-z0-9_]{2,20}$");
    private static final Pattern PASS_RE = Pattern.compile("^[\\x21-\\x7E]{4,32}$");

    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static boolean inProgress = false;
    private static AlertDialog dialog = null;

    public static void start(final FREContext ctx) {
        MAIN.post(new Runnable() {
            public void run() {
                startOnUi(ctx);
            }
        });
    }

    private static void startOnUi(final FREContext ctx) {
        if (ctx == null) {
            Log.w(TAG, "start: null ctx");
            return;
        }
        final Activity act = ctx.getActivity();
        if (act == null) {
            Log.w(TAG, "start: null activity");
            return;
        }
        if (inProgress) {
            Log.i(TAG, "auth already in progress");
            return;
        }
        inProgress = true;
        final SharedPreferences sp = act.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        final String user = sp.getString(KEY_USER, "");
        final String pass = sp.getString(KEY_PASS, "");
        if (user.length() > 0 && pass.length() > 0) {
            Log.i(TAG, "auto login as " + user);
            new Thread(new Runnable() {
                public void run() {
                    doRequest(ctx, sp, "login", user, pass, null, true);
                }
            }).start();
        } else {
            showDialog(ctx, sp, "", "", "");
        }
    }

    private static class DialogUi {
        AlertDialog dialog;
        EditText user;
        EditText pass;
        TextView status;
        Button btnLogin;
        Button btnRegister;
    }

    private static void showDialog(final FREContext ctx, final SharedPreferences sp,
                                   String presetUser, String presetPass, String initialMsg) {
        final Activity act = ctx.getActivity();
        if (act == null) {
            inProgress = false;
            return;
        }
        float density = act.getResources().getDisplayMetrics().density;
        int pad = (int) (16 * density);

        LinearLayout ll = new LinearLayout(act);
        ll.setOrientation(LinearLayout.VERTICAL);
        ll.setPadding(pad, pad / 2, pad, 0);

        TextView tip = new TextView(act);
        tip.setText("请输入账号密码，首次使用请点击“注册”");
        tip.setTextSize(13);
        ll.addView(tip);

        final EditText etUser = new EditText(act);
        etUser.setHint("用户名（2-20位字母/数字/下划线）");
        etUser.setSingleLine(true);
        etUser.setInputType(InputType.TYPE_CLASS_TEXT);
        etUser.setText(presetUser);
        ll.addView(etUser);

        final EditText etPass = new EditText(act);
        etPass.setHint("密码（4-32位字符）");
        etPass.setSingleLine(true);
        etPass.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        etPass.setText(presetPass);
        ll.addView(etPass);

        final TextView status = new TextView(act);
        status.setText(initialMsg == null ? "" : initialMsg);
        status.setTextColor(0xFFCC2222);
        status.setTextSize(13);
        ll.addView(status);

        AlertDialog.Builder b = new AlertDialog.Builder(act, android.R.style.Theme_DeviceDefault_Dialog_Alert);
        b.setTitle("萌江湖");
        b.setView(ll);
        b.setPositiveButton("登录", null);
        b.setNeutralButton("注册", null);
        b.setNegativeButton("取消", new DialogInterface.OnClickListener() {
            public void onClick(DialogInterface d, int which) {
                closeDialog();
            }
        });
        b.setOnCancelListener(new DialogInterface.OnCancelListener() {
            public void onCancel(DialogInterface d) {
                closeDialog();
            }
        });

        final AlertDialog dlg = b.create();
        dialog = dlg;
        dlg.show();

        final Button btnLogin = dlg.getButton(AlertDialog.BUTTON_POSITIVE);
        final Button btnReg = dlg.getButton(AlertDialog.BUTTON_NEUTRAL);
        btnLogin.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                onDialogButton(ctx, sp, dlg, etUser, etPass, status, btnLogin, btnReg, "login");
            }
        });
        btnReg.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                onDialogButton(ctx, sp, dlg, etUser, etPass, status, btnLogin, btnReg, "register");
            }
        });
    }

    private static void closeDialog() {
        if (dialog != null) {
            try {
                dialog.dismiss();
            } catch (Throwable t) {
                // ignore
            }
            dialog = null;
        }
        inProgress = false;
    }

    private static void onDialogButton(final FREContext ctx, final SharedPreferences sp, final AlertDialog dlg,
                                       final EditText etUser, final EditText etPass, final TextView status,
                                       final Button btnLogin, final Button btnReg, final String action) {
        final String user = etUser.getText().toString().trim();
        final String pass = etPass.getText().toString();
        if (!USER_RE.matcher(user).matches()) {
            status.setText("用户名需为2-20位字母、数字或下划线");
            return;
        }
        if (!PASS_RE.matcher(pass).matches()) {
            status.setText("密码需为4-32位字符，且不含空格");
            return;
        }
        status.setText("register".equals(action) ? "正在注册..." : "正在登录...");
        btnLogin.setEnabled(false);
        btnReg.setEnabled(false);
        etUser.setEnabled(false);
        etPass.setEnabled(false);

        final DialogUi ui = new DialogUi();
        ui.dialog = dlg;
        ui.user = etUser;
        ui.pass = etPass;
        ui.status = status;
        ui.btnLogin = btnLogin;
        ui.btnRegister = btnReg;
        final String act = action;
        new Thread(new Runnable() {
            public void run() {
                doRequest(ctx, sp, act, user, pass, ui, false);
            }
        }).start();
    }

    private static void doRequest(final FREContext ctx, final SharedPreferences sp, final String action,
                                  final String user, final String pass, final DialogUi ui, final boolean silent) {
        boolean ok = false;
        String err = null;
        boolean networkError = false;
        try {
            JSONObject req = new JSONObject();
            req.put("action", action);
            req.put("username", user);
            req.put("password", pass);
            JSONObject res = postLogin(req.toString());
            if (res.optInt("ret", -1) == 0) {
                ok = true;
            } else {
                String msg = res.optString("msg", "");
                if (msg.length() == 0) {
                    msg = "操作失败（" + res.optInt("ret", -1) + "）";
                }
                err = msg;
            }
        } catch (Throwable t) {
            Log.w(TAG, "login request failed", t);
            networkError = true;
            err = "无法连接服务器，请检查网络后重试";
        }

        final boolean fok = ok;
        final String ferr = err;
        final boolean fnet = networkError;
        MAIN.post(new Runnable() {
            public void run() {
                if (fok) {
                    sp.edit().putString(KEY_USER, user).putString(KEY_PASS, pass).commit();
                    if (ui != null && ui.dialog != null) {
                        try {
                            ui.dialog.dismiss();
                        } catch (Throwable t) {
                            // ignore
                        }
                    }
                    dialog = null;
                    inProgress = false;
                    dispatchResult(ctx, user, pass);
                } else if (ui != null) {
                    ui.user.setEnabled(true);
                    ui.pass.setEnabled(true);
                    ui.btnLogin.setEnabled(true);
                    ui.btnRegister.setEnabled(true);
                    ui.status.setText(ferr);
                } else if (silent) {
                    // silent auto-login failed
                    if (fnet) {
                        // keep saved credentials, let the user retry
                        showDialog(ctx, sp, user, pass, ferr);
                    } else {
                        // credentials rejected by the server
                        sp.edit().remove(KEY_USER).remove(KEY_PASS).commit();
                        showDialog(ctx, sp, user, "", ferr);
                    }
                }
            }
        });
    }

    private static JSONObject postLogin(String jsonBody) throws Exception {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(BASE_URL + "/login.php");
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(TIMEOUT_MS);
            conn.setReadTimeout(TIMEOUT_MS);
            conn.setRequestMethod("POST");
            conn.setDoOutput(true);
            conn.setDoInput(true);
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            byte[] data = jsonBody.getBytes("UTF-8");
            conn.setFixedLengthStreamingMode(data.length);
            OutputStream os = conn.getOutputStream();
            try {
                os.write(data);
                os.flush();
            } finally {
                try {
                    os.close();
                } catch (Throwable t) {
                    // ignore
                }
            }
            int code = conn.getResponseCode();
            InputStream is = (code >= 200 && code < 400) ? conn.getInputStream() : conn.getErrorStream();
            String text = readAll(is);
            Log.i(TAG, "login.php http " + code + " -> " + text);
            if (code < 200 || code >= 400) {
                throw new IOException("HTTP " + code);
            }
            return new JSONObject(text);
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private static String readAll(InputStream is) throws IOException {
        if (is == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        BufferedReader br = new BufferedReader(new InputStreamReader(is, "UTF-8"));
        try {
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
        } finally {
            try {
                br.close();
            } catch (Throwable t) {
                // ignore
            }
        }
        return sb.toString();
    }

    private static void dispatchResult(FREContext ctx, String user, String pass) {
        try {
            String code = escapeXml("acct:" + user + ":" + pass);
            String xml = "<root><authorizationCode>" + code
                    + "</authorizationCode><expiresIn>86400</expiresIn></root>";
            ctx.dispatchStatusEventAsync("login_result", xml);
            Log.i(TAG, "login_result dispatched for " + user);
        } catch (Throwable t) {
            Log.e(TAG, "dispatch login_result failed", t);
        }
    }

    private static String escapeXml(String s) {
        StringBuilder sb = new StringBuilder(s.length() + 16);
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '&': sb.append("&amp;"); break;
                case '<': sb.append("&lt;"); break;
                case '>': sb.append("&gt;"); break;
                case '"': sb.append("&quot;"); break;
                case '\'': sb.append("&apos;"); break;
                default: sb.append(c);
            }
        }
        return sb.toString();
    }
}
