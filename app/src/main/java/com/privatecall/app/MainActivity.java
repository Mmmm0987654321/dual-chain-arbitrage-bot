package com.privatecall.app;

import android.app.*;
import android.os.Bundle;
import android.content.*;
import android.net.Uri;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import org.json.JSONObject;
import java.net.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.*;

public class MainActivity extends Activity {
    final int BG=0xff10151f, PANEL=0xff202b3c, INK=0xffedf3fa, MUTED=0xffaab9ca, ACCENT=0xff176e64;
    LinearLayout root; EditText number; Spinner provider; TextView status, history; Button call; String token=""; boolean busy=false;
    android.content.SharedPreferences prefs;
    int dp(int x){ return (int)(getResources().getDisplayMetrics().density*x+.5f); }
    GradientDrawable bg(int c){ GradientDrawable d=new GradientDrawable(); d.setColor(c); d.setCornerRadius(dp(14)); return d; }
    TextView text(String s,int size,int c){TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(c);t.setPadding(dp(4),dp(7),dp(4),dp(7));return t;}
    Button button(String s,int color){Button b=new Button(this); b.setText(s);b.setTextColor(INK);b.setTextSize(17);b.setAllCaps(false);b.setBackground(bg(color));return b;}
    void add(View v,int height){LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,height<0?height:dp(height));p.setMargins(0,dp(5),0,dp(5));root.addView(v,p);}
    @Override public void onCreate(Bundle b){super.onCreate(b);prefs=getSharedPreferences("privatecall",MODE_PRIVATE);
        getWindow().setStatusBarColor(BG); getWindow().setNavigationBarColor(BG);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setBackgroundColor(BG);root=new LinearLayout(this);root.setOrientation(1);root.setPadding(dp(20),dp(36),dp(20),dp(32));scroll.addView(root);setContentView(scroll);
        TextView title=text("PrivateCall",30,INK);title.setTypeface(null,Typeface.BOLD);add(title,-2);add(text("Authorized calling • India",15,MUTED),-2);
        provider=new Spinner(this);String[] modes={"SIM dialer · personal number", "Exotel · assigned virtual number"};ArrayAdapter<String> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,modes);provider.setAdapter(a);provider.setBackground(bg(PANEL));add(provider,50);
        number=new EditText(this);number.setSingleLine(true);number.setInputType(InputType.TYPE_CLASS_PHONE);number.setTextColor(INK);number.setHintTextColor(MUTED);number.setHint("+91 phone number");number.setTextSize(24);number.setPadding(dp(12),0,dp(12),0);number.setBackground(bg(PANEL));add(number,64);
        String[][] keys={{"1","2","3"},{"4","5","6"},{"7","8","9"},{"+","0","⌫"}};
        for(String[] row:keys){LinearLayout r=new LinearLayout(this);for(String k:row){Button key=button(k,PANEL);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,dp(49),1);p.setMargins(dp(3),0,dp(3),0);r.addView(key,p);key.setOnClickListener(v->{String old=number.getText().toString(); if(k.equals("⌫")){if(!old.isEmpty())number.setText(old.substring(0,old.length()-1));} else if(!k.equals("+")||old.isEmpty()) number.append(k);number.setSelection(number.length());});}add(r,-2);}
        call=button("Continue to call",ACCENT);add(call,56);call.setOnClickListener(v->start());
        Button settings=button("Provider setup",PANEL);add(settings,46);settings.setOnClickListener(v->settings());
        Button privacy=button("Privacy & compatibility",PANEL);add(privacy,46);privacy.setOnClickListener(v->new AlertDialog.Builder(this).setTitle("Your data stays under your control").setMessage("No contacts, microphone, SMS, location, or call-log permission is requested. The dialer opens your system Phone app. Virtual mode sends the destination number to your own HTTPS backend and your telecom provider; they can process call metadata. Your backend access token is kept only in memory while the app runs. A masked request history is stored on this device; you can clear it. This app does not connect to ChatGPT or transmit your call information to it. Android 5.0+ is configured, but real-device compatibility has not been tested.").setPositiveButton("OK",null).show());
        status=text("SIM mode uses your normal phone number. Virtual mode needs an approved provider account and backend.",14,MUTED);add(status,-2);
        add(text("Request history (not call completion)",18,INK),-2);history=text(prefs.getString("history","No requests yet."),14,MUTED);add(history,-2);Button clear=button("Clear history",PANEL);add(clear,42);clear.setOnClickListener(v->{prefs.edit().remove("history").apply();history.setText("No requests yet.");});
    }
    String normalize(String s){s=s.replaceAll("[\\s()-]", "");if(s.matches("[6-9][0-9]{9}"))s="+91"+s;return s;}
    void log(String s,String n){String old=prefs.getString("history","");String stamp=new SimpleDateFormat("dd MMM HH:mm",Locale.US).format(new Date());String masked=n.substring(0,3)+"••••••"+n.substring(n.length()-4);String value=stamp+"  "+masked+"  "+s+"\n"+old;String[] lines=value.split("\n");if(lines.length>20){StringBuilder trimmed=new StringBuilder();for(int i=0;i<20;i++){if(i>0)trimmed.append("\n");trimmed.append(lines[i]);}value=trimmed.toString();}prefs.edit().putString("history",value).apply();history.setText(value);}
    void settings(){LinearLayout l=new LinearLayout(this);l.setOrientation(1);l.setPadding(dp(20),dp(12),dp(20),0);EditText url=new EditText(this);url.setSingleLine();url.setHint("https://your-backend.example");url.setText(prefs.getString("url",""));l.addView(url);EditText key=new EditText(this);key.setSingleLine();key.setHint("Private backend access token");key.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);key.setText(token);l.addView(key);new AlertDialog.Builder(this).setTitle("Authorized provider setup").setMessage("Use your own HTTPS backend. Access token stays in memory until app closes. Never enter telecom API credentials here.").setView(l).setNegativeButton("Cancel",null).setPositiveButton("Save",(d,w)->{String u=url.getText().toString().trim().replaceAll("/+$", "");try{URI x=new URI(u);if(!"https".equals(x.getScheme())||x.getHost()==null||x.getUserInfo()!=null||x.getQuery()!=null||x.getFragment()!=null||!(x.getPath().isEmpty()))throw new Exception();prefs.edit().putString("url",u).apply();token=key.getText().toString().trim();status.setText("Settings saved; connection not yet tested.");}catch(Exception e){status.setText("Enter a valid HTTPS origin (no path).");}}).show();}
    void start(){if(busy)return;String n=normalize(number.getText().toString());if(!n.matches("\\+91[6-9][0-9]{9}")){status.setText("Enter a valid Indian mobile number.");return;}if(provider.getSelectedItemPosition()==0){try{startActivity(new Intent(Intent.ACTION_DIAL,Uri.fromParts("tel",n,null)));log("Dialer opened",n);status.setText("Confirm the call in your phone dialer. Your SIM number may be displayed.");}catch(Exception e){status.setText("No phone dialer found.");}return;}
        String url=prefs.getString("url","");String secret=token;if(url.isEmpty()||secret.isEmpty()){status.setText("Set up your approved provider backend first.");return;}
        new AlertDialog.Builder(this).setTitle("Request real callback?").setMessage("Your registered phone rings first. The recipient then receives a call from your assigned provider number. Only call consenting contacts. Provider charges may apply.").setNegativeButton("Cancel",null).setPositiveButton("Request",(d,w)->send(url,secret,n)).show();}
    void send(String base,String secret,String n){busy=true;call.setEnabled(false);status.setText("Submitting request…");new Thread(()->{String result="Request failed";HttpURLConnection c=null;try{c=(HttpURLConnection)new URL(base+"/call").openConnection();c.setInstanceFollowRedirects(false);c.setConnectTimeout(10000);c.setReadTimeout(20000);c.setRequestMethod("POST");c.setRequestProperty("Authorization","Bearer "+secret);c.setRequestProperty("Content-Type","application/json");c.setDoOutput(true);byte[] data=new JSONObject().put("to",n).toString().getBytes(StandardCharsets.UTF_8);try(OutputStream o=c.getOutputStream()){o.write(data);}int code=c.getResponseCode();if(code==202)result="Provider accepted request; call not confirmed";else if(code==403)result="Recipient not approved";else if(code==401)result="Invalid access token";else if(code==429)result="Calling limit reached";else if(code==503)result="Provider not configured";else result="Request failed (HTTP "+code+")";}catch(Exception e){result="Network error; check provider before retrying";}finally{if(c!=null)c.disconnect();}final String r=result;runOnUiThread(()->{busy=false;call.setEnabled(true);status.setText(r);log(r,n);});}).start();}
}