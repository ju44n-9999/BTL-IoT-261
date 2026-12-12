import { deviceUI } from "../device";
import { requestId } from "../api";
import { useEffect, useRef, useState } from "react";
import { Navigate, Link } from "react-router-dom";
import { ApiError, api, apiBlob, type PurchaseOrder } from "../api";
import { useAuth } from "../auth";
import { getLocale, LanguageSwitch, useLanguage } from "../i18n";
import { ShoppingAdvisor } from "../components/ShoppingAdvisor";
import { ProductArt } from "../components/visuals";
type Item = { product_id?:string;product_facts_hash?:string; machine_id: string; machine_name: string; slot_code: string; product_name: string; sku: string; price: number; available: boolean };
export function Shop() {
 const { user, ready, logout } = useAuth(); const { language } = useLanguage();
 const tx = (vi: string,en: string) => language === "vi" ? vi : en;
 const [items,setItems]=useState<Item[]>([]),[order,setOrder]=useState<PurchaseOrder|null>(null);
 const attempt=useRef<{key:string;id:string}|null>(null);
 const [error,setError]=useState(""),[busy,setBusy]=useState(false),[qr,setQr]=useState("");
 useEffect(()=>{
  if(!user)return;
  let stopped=false,pending=false;
  const controller=new AbortController();
  async function refreshCatalog(){
   if(pending||document.hidden)return;
   pending=true;
   try{const catalog=await api<Item[]>("/api/v1/shop/catalog",{cache:"no-store",signal:controller.signal});if(!stopped)setItems(catalog);}
   catch(e){if(!stopped)setError((e as Error).message);}finally{pending=false;}
  }
  void refreshCatalog();
  api<PurchaseOrder[]>("/api/v1/shop/orders",{signal:controller.signal}).then(history=>{if(!stopped)setOrder(history.find(o=>["WAITING_PAYMENT","PAID","DISPENSING","REVIEW_REQUIRED"].includes(o.status))||null);}).catch(e=>{if(!stopped)setError(e.message);});
  const timer=window.setInterval(refreshCatalog,15000);
  window.addEventListener("focus",refreshCatalog);
  return()=>{stopped=true;controller.abort();clearInterval(timer);window.removeEventListener("focus",refreshCatalog);};
 },[user]);
 useEffect(()=>{if(!order)return;const timer=window.setInterval(()=>{api<PurchaseOrder>(`/api/v1/shop/orders/${order.id}`).then(setOrder).catch(e=>setError(e.message));},2500);return()=>clearInterval(timer);},[order?.id]);
 useEffect(()=>{let stop=false,url="";setQr("");if(order?.status==="WAITING_PAYMENT")apiBlob(`/api/v1/shop/orders/${order.id}/qr.svg`).then(b=>{url=URL.createObjectURL(b);if(!stop)setQr(url);else URL.revokeObjectURL(url);}).catch(e=>{if(!stop)setError(e.message);});return()=>{stop=true;if(url)URL.revokeObjectURL(url);};},[order?.id,order?.status]);
 if(!ready)return null;if(!user)return <Navigate to="/login" replace/>;
 async function buy(item:Item){const key=item.machine_id+":"+item.slot_code+":"+item.price+":"+(item.product_facts_hash||"");if(attempt.current?.key!==key)attempt.current={key,id:requestId()};setBusy(true);setError("");try{setOrder(await api<PurchaseOrder>("/api/v1/shop/orders",{method:"POST",body:JSON.stringify({machine_id:item.machine_id,slot_code:item.slot_code,request_id:attempt.current.id,expected_price:item.price,expected_product_id:item.product_id,expected_product_facts_hash:item.product_facts_hash})}));}catch(e){if(e instanceof ApiError&&["PRICE_CHANGED","PRODUCT_CHANGED"].includes(e.code)){setError(tx("Giá hoặc thông tin sản phẩm đã thay đổi. Hãy tư vấn lại trước khi mua.","Price or product information changed. Request fresh advice before buying."));attempt.current=null;api<Item[]>("/api/v1/shop/catalog").then(setItems).catch(()=>undefined);}else setError((e as Error).message);}finally{setBusy(false);}}
 async function action(name:string){if(!order)return;setBusy(true);setError("");try{setOrder(await api<PurchaseOrder>(`/api/v1/shop/orders/${order.id}/${name}`,{method:"POST"}));}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 const labels:Record<string,string>={WAITING_PAYMENT:tx("Chờ thanh toán","Awaiting payment"),PAID:tx("Đã nhận thanh toán mô phỏng","Simulated payment received"),DISPENSING:tx("Đang cấp sản phẩm","Dispensing"),COMPLETED:tx("Thành công — vui lòng nhận sản phẩm","Success — collect your product"),EXPIRED:tx("Đơn đã hết hạn","Order expired"),CANCELLED:tx("Đơn đã hủy","Order cancelled"),REVIEW_REQUIRED:tx("Chưa xác nhận được kết quả. Vui lòng liên hệ quản trị viên.","Result unconfirmed. Please contact the administrator."),REFUND_REQUIRED:tx("Cấp hàng thất bại. Khoản thanh toán mô phỏng cần được hoàn.","Dispensing failed. Simulated payment needs a refund."),REFUNDED:tx("Đã hoàn thanh toán mô phỏng","Simulated payment refunded")};
 const terminal=order && !["WAITING_PAYMENT","PAID","DISPENSING","REVIEW_REQUIRED"].includes(order.status);
 return <main style={{maxWidth:1100,margin:"auto",padding:24}}><header className="toolbar"><h1>VendoAI · {tx("Mua hàng","Shop")}</h1><LanguageSwitch/>{deviceUI&&<Link className="btn" to="/wifi">{tx("Kết nối Wi-Fi","Wi-Fi connection")}</Link>}<button className="btn" onClick={logout}>{tx("Đăng xuất","Sign out")}</button></header>
 <p>{tx("Thanh toán thử nghiệm · Không dùng tiền thật.","Test checkout · No real money.")}</p>
 {error&&<p className="form-error" role="alert">{error}</p>}
 {!order&&<ShoppingAdvisor catalog={items} onSelect={buy} checkoutBusy={busy}/>}
 {order?<section className="panel"><h2>{order.product_name}</h2><p>{new Intl.NumberFormat(getLocale(),{style:"currency",currency:"VND"}).format(order.amount)}</p><p role="status" aria-live="polite">{order.status === "SIMULATED_COMPLETED" ? tx("Đã hoàn tất mô phỏng. Bạn có thể tiếp tục mua hàng.","Simulation completed. You can continue shopping.") : order.dispense_failure_reason === "SIMULATED_SUCCESS" ? tx("Mô phỏng nhả hàng thành công. Đang chờ xác minh kết quả thực tế.","Simulated dispensing succeeded. Actual delivery still requires verification.") : labels[order.status]||order.status}</p>
 <ol><li>{tx("Chọn sản phẩm","Choose product")} ✓</li><li>{tx("Thanh toán","Payment")} {order.payment_status==="PAID"?"✓":"…"}</li><li>{tx("Nhận sản phẩm","Collect product")} {["COMPLETED","SIMULATED_COMPLETED"].includes(order.status)?"✓":"…"}</li></ol>
 {order.status==="WAITING_PAYMENT"&&<><p>{tx("Dùng camera điện thoại quét QR, mở đường dẫn và xác nhận thanh toán thử nghiệm.","Scan this QR with your phone camera, open the link and confirm the test payment.")}</p>{qr&&<img src={qr} alt={tx("Mã QR thanh toán thử nghiệm", "Test payment QR code")} style={{width:240,height:240,objectFit:"contain",background:"white"}}/>}<p>{order.reference}</p><button className="btn" disabled={busy} onClick={()=>action("cancel")}>{tx("Hủy đơn","Cancel order")}</button></>}
 {terminal&&<button className="btn" onClick={()=>{attempt.current=null;setOrder(null);}}>{tx("Tiếp tục mua hàng","Continue shopping")}</button>}</section>:<section className="shop-catalog" aria-label={tx("Danh mục sản phẩm","Product catalog")}><h2>{tx("Danh mục sản phẩm","Product catalog")}</h2><div className="product-grid">{items.map(i=><article className="panel" key={i.machine_id+i.slot_code}><span className="product-art"><ProductArt sku={i.sku} name={i.product_name}/></span><h2>{i.product_name}</h2><p>{i.machine_id} · {i.slot_code}</p><strong>{new Intl.NumberFormat(getLocale(),{style:"currency",currency:"VND"}).format(i.price)}</strong><p><button className="btn btn-primary" disabled={!i.available||busy} onClick={()=>buy(i)}>{i.available?tx("Mua ngay","Buy now"):tx("Tạm hết hàng / máy chưa sẵn sàng","Unavailable")}</button></p></article>)}</div></section>}</main>;
}
