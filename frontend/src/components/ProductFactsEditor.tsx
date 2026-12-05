import { useLanguage } from "../i18n";
import type { ProductFacts } from "../api";
export const emptyProductFacts: ProductFacts = {category:null,volume_ml:null,sugar_g:null,caffeine_mg:null,ingredients:null,attributes_source:null,attributes_verified:false};
export function facts(value: ProductFacts): ProductFacts { return Object.fromEntries(Object.keys(emptyProductFacts).map(k=>[k,value[k as keyof ProductFacts]])) as ProductFacts; }
export function ProductFactsEditor({value,onChange}:{value:ProductFacts;onChange:(change:Partial<ProductFacts>)=>void}){
 const {language}=useLanguage();const tx=(vi:string,en:string)=>language==="vi"?vi:en;
 const categories=[["water","Nước suối","Water"],["coffee","Cà phê","Coffee"],["tea","Trà","Tea"],["soft_drink","Nước ngọt","Soft drink"],["energy_drink","Nước tăng lực","Energy drink"],["snack","Đồ ăn vặt","Snack"],["other","Khác","Other"]];
 function change(data:Partial<ProductFacts>){onChange({...data,attributes_verified:false});}
 return <fieldset className="product-facts-editor"><legend>{tx("Thông tin cho tư vấn AI","AI recommendation facts")}</legend><p>{tx("Nhập theo nhãn của toàn bộ sản phẩm bán ra. Để trống nếu chưa biết; không nhập 0 thay cho dữ liệu thiếu.","Use label values for the whole item sold. Leave unknown values blank; do not use zero for missing data.")}</p>
 <label className="field"><span>{tx("Loại sản phẩm","Category")}</span><select value={value.category||""} onChange={e=>change({category:(e.target.value||null) as ProductFacts["category"]})}><option value="">{tx("Chưa xác định","Unknown")}</option>{categories.map(([key,vi,en])=><option key={key} value={key}>{tx(vi,en)}</option>)}</select></label>
 <div className="advisor-filters">{([['volume_ml','Dung tích (ml)','Volume (ml)',1,10000],['sugar_g','Đường mỗi sản phẩm (g)','Sugar per item (g)',0,1000],['caffeine_mg','Caffeine mỗi sản phẩm (mg)','Caffeine per item (mg)',0,10000]] as const).map(([key,vi,en,min,max])=><label className="field" key={key}><span>{tx(vi,en)}</span><input type="number" min={min} max={max} step={key==="volume_ml"?1:0.01} value={value[key]??""} onChange={e=>change({[key]:e.target.value===""?null:Number(e.target.value)})}/></label>)}</div>
 <label className="field"><span>{tx("Thành phần trên nhãn","Ingredients on label")}</span><textarea maxLength={2000} value={value.ingredients||""} onChange={e=>change({ingredients:e.target.value||null})}/></label>
 <label className="field"><span>{tx("Nguồn / nhãn đã kiểm tra","Reviewed source / label")}</span><input maxLength={300} required={value.attributes_verified} value={value.attributes_source||""} onChange={e=>change({attributes_source:e.target.value||null})}/></label>
 <label className="inline"><input type="checkbox" checked={value.attributes_verified} onChange={e=>onChange({attributes_verified:e.target.checked})}/>{tx("Tôi đã đối chiếu các thông tin trên với nguồn ghi rõ","I verified these facts against the stated source")}</label></fieldset>;
}
