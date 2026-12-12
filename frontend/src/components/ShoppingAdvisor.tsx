import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api";
import { useLanguage, getLocale } from "../i18n";
import { ProductArt } from "./visuals";
export type ShopItem = {product_id?:string;product_facts_hash?:string;machine_id:string;machine_name:string;slot_code:string;product_name:string;sku:string;price:number;available:boolean};
type Preferences={max_price:number|null;budget_inclusive:boolean;category:"beverage"|"snack"|null;kind:string|null;max_sugar_g:number|null;caffeine:"any"|"free"|"with";exclude_categories:string[]};
type Advice={mode:string;model_status:string;model:string|null;preferences:Preferences;needs_clarification:boolean;message:string;warnings:string[];items:(ShopItem&{reasons:string[];attributes_source:string|null;attributes_verified:boolean;ingredients?:string|null;volume_ml?:number|null})[];as_of:string;expires_at:string;latency_ms:number};
export function ShoppingAdvisor({catalog,onSelect,checkoutBusy}:{catalog:ShopItem[];onSelect:(item:ShopItem)=>Promise<void>;checkoutBusy:boolean}){
 const {language}=useLanguage();const tx=(vi:string,en:string)=>language==="vi"?vi:en;
 const machines=Array.from(new Map(catalog.map(i=>[i.machine_id,i.machine_name])).entries());
 const [machine,setMachine]=useState(""),[query,setQuery]=useState(""),[budget,setBudget]=useState(""),[category,setCategory]=useState(""),[sugar,setSugar]=useState(false),[caffeine,setCaffeine]=useState(false);
 const [busy,setBusy]=useState(false),[error,setError]=useState(""),[advice,setAdvice]=useState<Advice|null>(null),[now,setNow]=useState(Date.now());
 useEffect(()=>()=>{generation.current++;},[]);
 const request=useRef(0),generation=useRef(0);const currentLanguage=useRef(language);currentLanguage.current=language;
 useEffect(()=>{if(!machine&&machines.length)setMachine(machines[0][0]);},[catalog,machine]);
 useEffect(()=>{setAdvice(null);setError("");request.current++;setBusy(false);},[machine,language]);
 useEffect(()=>{if(!advice)return;const id=window.setInterval(()=>setNow(Date.now()),1000);return()=>clearInterval(id);},[advice]);
 function edit(){setAdvice(null);request.current++;setBusy(false);}
 async function submit(e:FormEvent){e.preventDefault();if(!machine||busy)return;const version=++request.current,epoch=generation.current,lang=language;setBusy(true);setError("");setAdvice(null);
 try{const response=await api<Advice>("/api/v1/shop/advisor",{method:"POST",body:JSON.stringify({machine_id:machine,message:query,language,preferences:{max_price:budget===""?null:Number(budget),category:category||null,max_sugar_g:sugar?0:null,caffeine:caffeine?"free":"any"}})});if(version===request.current&&epoch===generation.current&&lang===currentLanguage.current){setAdvice(response);setNow(Date.now());}}
 catch(e){if(version===request.current&&epoch===generation.current)setError((e as Error).message);}finally{if(version===request.current)setBusy(false);}}
 const money=(n:number)=>new Intl.NumberFormat(getLocale(),{style:"currency",currency:"VND",maximumFractionDigits:2}).format(n);
 const expired=advice?now>=new Date(advice.expires_at).getTime():false;
 const categoryLabel=(key:string)=>({water:tx("Nước suối","Water"),coffee:tx("Cà phê","Coffee"),tea:tx("Trà","Tea"),soft_drink:tx("Nước ngọt","Soft drink"),energy_drink:tx("Nước tăng lực","Energy drink"),snack:tx("Đồ ăn vặt","Snack"),beverage:tx("Đồ uống","Beverage")} as Record<string,string>)[key]||key;
 return <section className="panel shopping-advisor" aria-labelledby="advisor-title"><div className="toolbar"><div><h2 id="advisor-title">{tx("Bạn muốn dùng gì?","What would you like?")}</h2><p>{tx("Tìm sản phẩm phù hợp với sở thích của bạn.","Find products that suit your preferences.")}</p></div></div>
 {machines.length===0&&<p>{tx("Chưa có sản phẩm được gắn vào máy để tư vấn.","No products are assigned to a machine yet.")}</p>}
 <form onSubmit={submit}><label className="field"><span>{tx("Máy bán hàng","Vending machine")}</span><select value={machine} onChange={e=>{setMachine(e.target.value);edit();}} required disabled={busy}>{machines.map(([id,name])=><option key={id} value={id}>{id} · {name}</option>)}</select></label>
 <label className="field"><span>{tx("Mô tả mong muốn","Describe your preferences")}</span><textarea maxLength={500} value={query} onChange={e=>{setQuery(e.target.value);edit();}} placeholder={tx("Bạn muốn loại sản phẩm nào?","What kind of product would you like?")}/></label>
 <div className="advisor-filters"><label className="field"><span>{tx("Giá tối đa (VND)","Maximum price (VND)")}</span><input type="number" min={0} max={1000000} step="0.01" value={budget} onChange={e=>{setBudget(e.target.value);edit();}}/></label><label className="field"><span>{tx("Loại hàng","Product type")}</span><select value={category} onChange={e=>{setCategory(e.target.value);edit();}}><option value="">{tx("Bất kỳ","Any")}</option><option value="beverage">{tx("Đồ uống","Beverages")}</option><option value="snack">{tx("Đồ ăn vặt","Snacks")}</option></select></label></div>
 <div className="advisor-filters"><label className="inline"><input type="checkbox" checked={sugar} onChange={e=>{setSugar(e.target.checked);edit();}}/>{tx("0 g đường mỗi sản phẩm","0 g sugar per item")}</label><label className="inline"><input type="checkbox" checked={caffeine} onChange={e=>{setCaffeine(e.target.checked);edit();}}/>{tx("0 mg caffeine mỗi sản phẩm","0 mg caffeine per item")}</label></div>
 <button className="btn btn-primary" disabled={busy||!machine||checkoutBusy}>{busy?tx("Đang tìm lựa chọn phù hợp…","Finding suitable products…"):tx("Tư vấn cho tôi","Recommend for me")}</button></form>
 {error&&<p role="alert" className="form-error">{error}</p>}
 {advice&&<div className="advisor-results"><p role="status" aria-live="polite">{advice.message}</p>
 <div className="advisor-criteria" aria-label={tx("Điều kiện đã hiểu","Recognized conditions")}>
 {advice.preferences.max_price!==null&&<span>{advice.preferences.budget_inclusive?"≤":"<"} {money(advice.preferences.max_price)}</span>}
 {advice.preferences.category&&<span>{categoryLabel(advice.preferences.category)}</span>}{advice.preferences.kind&&<span>{categoryLabel(advice.preferences.kind)}</span>}
 {advice.preferences.max_sugar_g!==null&&<span>≤ {advice.preferences.max_sugar_g} g {tx("đường mỗi sản phẩm","sugar per item")}</span>}
 {advice.preferences.caffeine!=="any"&&<span>{advice.preferences.caffeine==="free"?"0 mg":"> 0 mg"} caffeine</span>}
 {advice.preferences.exclude_categories.map(key=><span key={key}>{tx("Không chọn","Exclude")} {categoryLabel(key)}</span>)}</div>
 {advice.warnings.map(w=><p className="permission-hint" key={w}>{w}</p>)}
 <div className="product-grid">{advice.items.map(item=><article className="catalog-card" key={item.machine_id+item.slot_code}><span className="product-art"><ProductArt sku={item.sku} name={item.product_name}/></span><h3>{item.product_name}</h3><strong>{money(item.price)}</strong><small>{item.machine_id} · {item.slot_code}</small><ul>{item.reasons.map(r=><li key={r}>{r}</li>)}</ul>{item.attributes_verified?<details><summary>{tx("Thông tin theo nhãn đã đối chiếu","Reviewed label information")}</summary>{item.volume_ml&&<p>{item.volume_ml} ml</p>}<p>{item.ingredients||tx("Chưa có thông tin thành phần","Ingredients not recorded")}</p>{item.attributes_source&&<small>{tx("Nguồn","Source")}: {item.attributes_source}</small>}</details>:<small>{tx("Chưa có thông tin nhãn đã đối chiếu","Reviewed label information not available")}</small>}<button className="btn btn-primary" disabled={expired||checkoutBusy||busy} onClick={()=>onSelect(item)}>{tx("Chọn mua","Choose product")}</button></article>)}</div>
 <small>{tx("Cập nhật lúc","Checked at")}: {new Date(advice.as_of).toLocaleTimeString(getLocale())}</small>
 {expired&&<p className="permission-hint">{tx("Gợi ý đã hết hạn. Hãy tư vấn lại để cập nhật tồn kho.","Suggestions expired. Request new advice to refresh availability.")}</p>}</div>}</section>;
}
