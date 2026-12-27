package gt.caza

import java.net.URI
import java.net.URL
import java.io.File
import java.time.OffsetDateTime
import java.text.Normalizer
import org.json.JSONObject
import android.util.AtomicFile

const val FEED = "https://luisandrino.github.io/cazaofertas-gt/data/deals.json"
data class Item(val url:String,val name:String,val store:String,val category:String,
    val market:String,val price:Double,val ref:Double?,val historical:Boolean,
    val current:Boolean,val stock:Boolean?,val history:List<Double>,val condition:String,
    val image:String?,val score:Int,val seen:String) {
    val index = fold("$name $store $category")
    fun matches(query:String,region:String,cat:String,fresh:Boolean,available:Boolean) =
        (region=="Todos" || region==market) && (cat=="Todas" || cat==category) &&
        (!fresh || current) && (!available || (current && stock==true)) &&
        fold(query).split(" ").all { it in index }
}
private val accents = Regex("\\p{M}+")
fun fold(value:String)=Normalizer.normalize(value.lowercase(),Normalizer.Form.NFD)
    .replace(accents,"")
data class Catalog(val at:String,val items:List<Item>)
fun safe(s:String)=runCatching { URI(s).run { scheme=="https" && host!=null && userInfo==null } }.getOrDefault(false)
fun parse(raw:String):Catalog {
    val root=JSONObject(raw)
    val at=root.getString("generated_at")
    OffsetDateTime.parse(at)
    val list=root.getJSONArray("deals")
    require(list.length() in 1..20000 && root.getInt("total_deals")==list.length())
    val items=buildList<Item> {
        for(i in 0 until list.length()) {
            val d=list.getJSONObject(i)
            val url=d.getString("url")
            val price=d.getDouble("price")
            val market=d.getString("region")
            if(!safe(url)||price<=0||!price.isFinite()||
                mapOf("GT" to "GTQ","US" to "USD")[market]!=d.getString("currency")) continue
            val points=d.optJSONArray("spark")
            add(Item(url,d.getString("title"),d.getString("store"),d.getString("category_label"),
                market,price,d.optDouble("ref_price").takeIf { it.isFinite()&&it>price },
                d.optString("ref_basis")=="historial",at==d.optString("last_seen"),
                d.opt("available") as? Boolean,
                List(points?.length()?:0){points!!.optDouble(it)}.filter{it.isFinite()&&it>0},
                d.optString("condition","Sin clasificar"),d.optString("image").takeIf(::safe),
                d.optInt("score"), d.optString("last_seen")))
        }
    }.distinctBy{it.url}.sortedByDescending{it.score}
    require(items.isNotEmpty())
    return Catalog(at,items)
}
class Cache(file:File) {
    private val disk=AtomicFile(file)
    fun read()=runCatching { parse(disk.readFully().decodeToString()) }.getOrNull()
    fun update(bytes:ByteArray):Catalog {
        val next=parse(bytes.decodeToString(throwOnInvalidSequence=true))
        val stream=disk.startWrite()
        try { stream.write(bytes);disk.finishWrite(stream) }
        catch(e:Exception){disk.failWrite(stream);throw e}
        return next
    }
}
fun fetch():ByteArray {
    val conn=URL(FEED).openConnection() as javax.net.ssl.HttpsURLConnection
    conn.connectTimeout=10000
    conn.readTimeout=20000
    conn.instanceFollowRedirects=false
    try {
        require(conn.responseCode==200)
        return conn.inputStream.use { input ->
            val output=java.io.ByteArrayOutputStream()
            val buffer=ByteArray(16384)
            while(true){
                val n=input.read(buffer)
                if(n<0) break
                require(output.size()+n<=16*1024*1024)
                output.write(buffer,0,n)
            }
            output.toByteArray()
        }
    } finally { conn.disconnect() }
}
fun landed(price:Double,rate:Double,shipping:Double,duty:Double,vat:Double):Double {
    require(rate>0 && listOf(price,rate,shipping,duty,vat).all{it.isFinite() && it>=0})
    return ((price+shipping)*(1+duty/100)*(1+vat/100)*rate).also{require(it.isFinite())}
}
