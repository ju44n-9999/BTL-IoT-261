import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import { api, token } from "../api";
import { useAuth } from "../auth";
import { deviceUI } from "../device";
import { LanguageSwitch, useLanguage } from "../i18n";
export function Wifi(){
 const {user,ready}=useAuth();const {language}=useLanguage();const tx=(vi:string,en:string)=>language==="vi"?vi:en;
 const [nonce,setNonce]=useState(""),[ssid,setSsid]=useState(""),[password,setPassword]=useState(""),[backend,setBackend]=useState("");
 const [busy,setBusy]=useState(false),[error,setError]=useState(""),[saved,setSaved]=useState(false);
 useEffect(()=>{if(deviceUI)fetch("/device/network/challenge").then(r=>{if(!r.ok)throw Error("Device unavailable");return r.json();}).then(b=>setNonce(b.nonce)).catch(e=>setError(e.message));},[]);
 if(!ready)return null;
 if(!deviceUI&&!user)return <Navigate to="/login" replace/>;
 if(user&&user.role!=="ADMIN")return <Navigate to={user.role==="CUSTOMER"?"/shop":"/overview"} replace/>;
 async function apply(envelope:unknown){const r=await fetch("/device/network",{method:"POST",headers:{"Content-Type":"application/json","Authorization":`Bearer ${token()||""}`},body:JSON.stringify(envelope)});if(!r.ok)throw Error(tx("Cấu hình không hợp lệ, không được admin ký hoặc thuộc phiên khởi động khác.","Configuration is invalid, not admin-authorized or belongs to another boot."));setSaved(true);setPassword("");}
 async function submit(e:FormEvent){e.preventDefault();setBusy(true);setError("");setSaved(false);try{const envelope=await api<unknown>("/api/v1/provisioning/authorize",{method:"POST",body:JSON.stringify({nonce,ssid,password,backend_url:backend})});if(deviceUI)await apply(envelope);else{const url=URL.createObjectURL(new Blob([JSON.stringify(envelope)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="vendoai-wifi.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);setSaved(true);setPassword("");}}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <main style={{maxWidth:760,margin:"auto",padding:24}}><header className="toolbar"><h1>{tx("Kết nối Wi-Fi","Wi-Fi connection")}</h1><LanguageSwitch/></header><section className="panel">
 <p>{tx("Chỉ admin backend được cấp cấu hình. Không cần nhập MAC hoặc mã cấu hình Serial.","Only a backend administrator can authorize configuration. No MAC or Serial setup key required.")}</p>
 {deviceUI&&<><label className="field"><span>{tx("Mã phiên thiết bị — sao chép để admin cấp cấu hình lần đầu","Device session — copy for initial admin authorization")}</span><input readOnly value={nonce}/></label>
 <p>{tx("Lần đầu: mở trang Wi-Fi trên web backend bằng tài khoản admin, nhập mã phiên này và tải file cấu hình. Quay lại đây để nhập file; không khởi động lại ESP32 giữa hai bước.","First setup: sign in as admin on the backend Wi-Fi page, enter this session and download the configuration. Return here to import it; keep the ESP32 powered on.")}</p>
 <label className="field"><span>{tx("Nhập cấu hình admin đã cấp","Import admin-authorized configuration")}</span><input type="file" accept="application/json,.json" disabled={busy} onChange={async e=>{const f=e.target.files?.[0];if(!f)return;setBusy(true);setError("");try{if(f.size>4096)throw Error("File too large");await apply(JSON.parse(await f.text()));}catch(err){setError((err as Error).message);}finally{setBusy(false);e.target.value="";}}}/></label></>}
 {user?.role==="ADMIN"&&<form onSubmit={submit}>
 {!deviceUI&&<label className="field"><span>{tx("Mã phiên từ trang Wi-Fi của ESP32","Session from the ESP32 Wi-Fi page")}</span><input value={nonce} pattern="[0-9a-f]{16}" required onChange={e=>setNonce(e.target.value)}/></label>}
 <label className="field"><span>SSID</span><input required maxLength={32} value={ssid} onChange={e=>setSsid(e.target.value)}/></label>
 <label className="field"><span>{tx("Mật khẩu Wi-Fi","Wi-Fi password")}</span><input type="password" autoComplete="new-password" maxLength={63} value={password} onChange={e=>setPassword(e.target.value)}/></label>
 <label className="field"><span>{tx("Địa chỉ backend trong LAN","Backend LAN address")}</span><input required type="url" placeholder="http://192.168.2.167:8000" value={backend} onChange={e=>setBackend(e.target.value)}/></label>
 <button className="btn btn-primary" disabled={busy||!nonce}>{deviceUI?tx("Lưu và kết nối STA","Save and connect STA"):tx("Cấp file cấu hình","Authorize configuration file")}</button></form>}
 {error&&<p className="form-error" role="alert">{error}</p>}{saved&&<p role="status">{deviceUI?tx("Đã lưu. Thiết bị đang kết nối Wi-Fi; AP vẫn bật để khôi phục khi cần.","Saved. The device is connecting; its AP remains available for recovery."):tx("Đã tạo file. File chứa mật khẩu Wi-Fi, chỉ chuyển cho thiết bị cần cấu hình.","File created. It contains the Wi-Fi password; share it only with the intended device.")}</p>}
 <Link className="btn" to="/overview">{tx("Về giao diện chính","Open dashboard")}</Link></section></main>;
}
