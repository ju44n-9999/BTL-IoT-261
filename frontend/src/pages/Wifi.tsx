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
 <p>{tx("Chỉ quản trị viên được thay đổi kết nối Wi-Fi của máy.","Only an administrator can change the machine’s Wi-Fi connection.")}</p>
 {deviceUI&&<><label className="field"><span>{tx("Mã kết nối thiết bị","Device connection code")}</span><input readOnly value={nonce}/></label>
 <p>{tx("Lần kết nối đầu tiên: đăng nhập trang quản trị trên máy tính, mở mục Wi-Fi, nhập mã bên trên và tải file kết nối. Sau đó chọn file tại đây. Giữ thiết bị bật cho đến khi hoàn tất.","For the first connection, sign in to the management website on your computer, open Wi-Fi, enter the code above and download the connection file. Import that file here. Keep the device powered on until finished.")}</p>
 <label className="field"><span>{tx("Nhập cấu hình admin đã cấp","Import admin-authorized configuration")}</span><input type="file" accept="application/json,.json" disabled={busy} onChange={async e=>{const f=e.target.files?.[0];if(!f)return;setBusy(true);setError("");try{if(f.size>4096)throw Error("Connection file is too large");await apply(JSON.parse(await f.text()));}catch(err){setError((err as Error).message);}finally{setBusy(false);e.target.value="";}}}/></label></>}
 {user?.role==="ADMIN"&&<form onSubmit={submit}>
 {!deviceUI&&<label className="field"><span>{tx("Mã kết nối trên trang Wi-Fi của thiết bị","Connection code from the device Wi-Fi page")}</span><input value={nonce} pattern="[0-9a-f]{16}" required onChange={e=>setNonce(e.target.value)}/></label>}
 <label className="field"><span>SSID</span><input required maxLength={32} value={ssid} onChange={e=>setSsid(e.target.value)}/></label>
 <label className="field"><span>{tx("Mật khẩu Wi-Fi","Wi-Fi password")}</span><input type="password" autoComplete="new-password" maxLength={63} value={password} onChange={e=>setPassword(e.target.value)}/></label>
 <label className="field"><span>{tx("Địa chỉ máy chủ","Server address")}</span><input required type="url" placeholder={tx("Nhập địa chỉ máy chủ của bạn", "Enter your server address")} value={backend} onChange={e=>setBackend(e.target.value)}/></label>
 <button className="btn btn-primary" disabled={busy||!nonce}>{deviceUI?tx("Lưu và kết nối Wi-Fi","Save and connect to Wi-Fi"):tx("Cấp file cấu hình","Authorize configuration file")}</button></form>}
 {error&&<p className="form-error" role="alert">{error}</p>}{saved&&<p role="status">{deviceUI?tx("Đã lưu. Thiết bị đang kết nối Wi-Fi; mạng Wi-Fi riêng của thiết bị vẫn khả dụng khi cần kết nối lại.","Saved. The device is connecting; its own Wi-Fi remains available for reconnection."):tx("Đã tạo file. File chứa mật khẩu Wi-Fi, chỉ chuyển cho thiết bị cần cấu hình.","File created. It contains the Wi-Fi password; share it only with the intended device.")}</p>}
 <Link className="btn" to="/overview">{tx("Về giao diện chính","Open dashboard")}</Link></section></main>;
}
