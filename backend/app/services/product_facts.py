"""Version product facts without treating an ordinary price update as a new label."""
import hashlib,json

def facts_hash(product):
    body={"id":str(product.id),"sku":product.sku,"name":product.name,
          "category":product.category,"volume_ml":product.volume_ml,
          "sugar_g":float(product.sugar_g) if product.sugar_g is not None else None,
          "caffeine_mg":float(product.caffeine_mg) if product.caffeine_mg is not None else None,
          "ingredients":product.ingredients or "","attributes_source":product.attributes_source or "",
          "attributes_verified":bool(product.attributes_verified)}
    return hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
