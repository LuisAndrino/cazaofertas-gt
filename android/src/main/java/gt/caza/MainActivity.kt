package gt.caza

import android.os.Bundle
import android.content.Context
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.text.style.TextOverflow
import coil.compose.AsyncImage
import kotlinx.coroutines.*
import java.util.Locale

class MainActivity:ComponentActivity(){
    override fun onCreate(savedInstanceState:Bundle?){
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val cache=remember{Cache(filesDir.resolve("catalog.json"))}
            var catalog by remember { mutableStateOf<Catalog?>(null) }
            var status by remember { mutableStateOf("Cargando…") }
            var tick by remember { mutableIntStateOf(0) }
            LaunchedEffect(tick){
                status="Actualizando…"
                if(catalog==null) catalog=withContext(Dispatchers.IO){cache.read()}
                try {
                    catalog=withContext(Dispatchers.IO){cache.update(fetch())}
                    status=""
                } catch(e:CancellationException){throw e}
                catch(e:Exception){status=if(catalog==null)"Sin datos. Revisa la conexión." else "Sin actualizar · copia local"}
            }
            Store(catalog,status){tick++}
        }
    }
}

fun money(n:Double,market:String)=(if(market=="US")"US$ " else "Q ")+String.format(Locale.US,"%,.2f",n)

@Composable
fun Store(catalog:Catalog?,status:String,reload:()->Unit){
    val context=LocalContext.current
    val prefs=remember{context.getSharedPreferences("local",Context.MODE_PRIVATE)}
    var theme by remember{mutableStateOf(prefs.getString("theme","Sistema")!!)}
    var saved by remember{mutableStateOf(prefs.getStringSet("saved",emptySet())!!.toSet())}
    var compare by remember{mutableStateOf(prefs.getStringSet("compare",emptySet())!!.toSet())}
    var query by rememberSaveable{mutableStateOf("")}
    var region by rememberSaveable{mutableStateOf("Todos")}
    var category by rememberSaveable{mutableStateOf("Todas")}
    var fresh by rememberSaveable{mutableStateOf(false)}
    var stock by rememberSaveable{mutableStateOf(false)}
    var page by rememberSaveable{mutableStateOf("Ofertas")}
    var panel by rememberSaveable{mutableStateOf("")}
    var detail by rememberSaveable{mutableStateOf("")}
    val all=catalog?.items.orEmpty()
    val categories=remember(all){listOf("Todas")+all.map{it.category}.distinct().sorted()}
    val rows=remember(all,query,region,category,fresh,stock,page,saved,compare,detail){
        all.filter { when {
            detail!="" -> it.url==detail
            page=="Comparar" -> it.url in compare
            page=="Favoritos" -> it.url in saved
            else -> it.matches(query,region,category,fresh,stock)
        }}
    }
    val dark=theme=="Oscuro" || (theme=="Sistema" && isSystemInDarkTheme())
    val colors=if(dark) darkColorScheme(primary=Color(0xff9ccaff),background=Color(0xff111216))
        else lightColorScheme(primary=Color(0xff045abc),background=Color(0xfff3f5f8),surface=Color.White)
    MaterialTheme(colorScheme=colors){
        BackHandler(detail!="" || page!="Ofertas"){
            if(detail!="") detail="" else page="Ofertas"
        }
        if(panel!="") AlertDialog(onDismissRequest={panel=""},title={Text(panel)},text={
            Column(Modifier.verticalScroll(rememberScrollState())){
                if(panel=="Ajustes"){
                    Text("Apariencia")
                    for(t in listOf("Sistema","Claro","Oscuro")) FilterChip(theme==t,{
                        theme=t;prefs.edit().putString("theme",t).apply()
                    },{Text(t)})
                    Text("Precios de tienda. Los porcentajes comparan el precio actual con la mediana histórica o con una referencia publicada por el vendedor. Confirma existencia y envío antes de comprar.")
                    Text("Favoritos y comparación se guardan en este dispositivo.")
                }else{
                    Text("Mercado")
                    Choices(listOf("Todos","GT","US"),region){region=it}
                    FilterChip(fresh,{fresh=!fresh},{Text("Solo último corte")})
                    FilterChip(stock,{stock=!stock},{Text("En stock en el último corte")})
                    Text("Categoría")
                    categories.forEach{cat->TextButton({category=cat;panel=""}){Text(if(cat==category)"✓ $cat" else cat)}}
                }
            }
        },confirmButton={TextButton({panel=""}){Text("Listo")}},dismissButton={
            if(panel=="Filtros")TextButton({category="Todas";region="Todos";query="";fresh=false;stock=false}){Text("Limpiar")}
        })
        Surface(Modifier.fillMaxSize(),color=colors.background){
            Column(Modifier.safeDrawingPadding().imePadding().padding(horizontal=16.dp)){
                Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween){
                    if(detail!="") TextButton({detail=""}){Text("‹ Volver")}
                    else Text("Cazaofertas",Modifier.padding(top=10.dp),style=MaterialTheme.typography.titleLarge,fontWeight=FontWeight.Bold)
                    TextButton({panel="Ajustes"}){Text("Ajustes")}
                }
                if(detail==""){
                    Choices(listOf("Ofertas","Favoritos","Comparar"),page){page=it}
                    if(page=="Ofertas"){
                        Row(verticalAlignment=androidx.compose.ui.Alignment.CenterVertically){
                            OutlinedTextField(query,{query=it},Modifier.weight(1f),singleLine=true,
                                placeholder={Text("Buscar producto o tienda")},shape=RoundedCornerShape(18.dp))
                            TextButton({panel="Filtros"}){Text("Filtros")}
                        }
                        Choices(categories,category){category=it}
                    }
                    if(page=="Comparar"&&compare.isNotEmpty())TextButton({
                        compare=emptySet();prefs.edit().remove("compare").apply()
                    }){Text("Vaciar comparación")}
                }
                Row(verticalAlignment=androidx.compose.ui.Alignment.CenterVertically){
                    Text(listOfNotNull(status.takeIf{it.isNotEmpty()},catalog?.let{"Corte "+it.at.take(16).replace("T"," ")+" GT"}).joinToString(" · "),
                        Modifier.weight(1f),style=MaterialTheme.typography.bodySmall)
                    TextButton(reload,enabled=!status.endsWith("…")){Text("Actualizar")}
                }
                if(rows.isEmpty()&&catalog!=null)Text(if(page=="Comparar")"Selecciona hasta tres productos para comparar." else "Sin resultados. Revisa los filtros o vuelve al catálogo.")
                val list=rememberLazyListState()
                LaunchedEffect(query,region,category,fresh,stock,page){list.scrollToItem(0)}
                LazyColumn(state=if(detail=="")list else rememberLazyListState(),verticalArrangement=Arrangement.spacedBy(14.dp)){
                    items(rows,key={it.url}){d->
                        Product(d,detail!=""||page=="Comparar",d.url in saved,d.url in compare,
                            {detail=d.url},{
                                saved=if(d.url in saved)saved-d.url else saved+d.url
                                prefs.edit().putStringSet("saved",saved).apply()
                            },{
                                if(d.url in compare) compare=compare-d.url
                                else if(compare.size<3)compare=compare+d.url
                                else Toast.makeText(context,"Máximo tres productos",Toast.LENGTH_SHORT).show()
                                prefs.edit().putStringSet("compare",compare).apply()
                            })
                    }
                }
            }
        }
    }
}

@Composable
fun Choices(options:List<String>,active:String,choose:(String)->Unit){
    LazyRow(horizontalArrangement=Arrangement.spacedBy(8.dp)){
        items(options){s->FilterChip(s==active,{choose(s)},{Text(s)})}
    }
}

@Composable
fun Product(d:Item,full:Boolean,saved:Boolean,compared:Boolean,open:()->Unit,save:()->Unit,select:()->Unit){
    val browser=LocalUriHandler.current
    val context=LocalContext.current
    Surface(shape=RoundedCornerShape(22.dp),modifier=Modifier.fillMaxWidth()){
        Column(Modifier.padding(16.dp),verticalArrangement=Arrangement.spacedBy(6.dp)){
            Row(Modifier.fillMaxWidth().clickable(onClickLabel="Ver detalle",onClick=open)){
                if(d.image!=null) AsyncImage(d.image,null,Modifier.size(96.dp).background(Color.White,RoundedCornerShape(12.dp)).padding(6.dp))
                Column(Modifier.weight(1f).padding(start=10.dp)){
                    Text(d.store+" · "+d.condition,style=MaterialTheme.typography.labelMedium)
                    Text(d.name,fontWeight=FontWeight.SemiBold,maxLines=if(full)Int.MAX_VALUE else 3,overflow=TextOverflow.Ellipsis)
                }
            }
            Text(money(d.price,d.market),style=MaterialTheme.typography.headlineSmall,fontWeight=FontWeight.Bold)
            d.ref?.let{
                val basis=if(d.historical)"mediana histórica" else "precio publicado, sin verificar"
                Text(String.format(Locale.US,"−%.1f%%",100*(it-d.price)/it)+" vs. "+basis+" · "+money(it,d.market))
            }?:Text("Sin referencia verificable")
            Text(when{!d.current->"Precio y stock sin actualizar";d.stock==true->"Stock informado en el corte";d.stock==false->"Agotado";else->"Stock sin confirmar"},
                color=MaterialTheme.colorScheme.primary)
            if(full){
                Text(d.category+" · "+d.seen.take(16).replace("T"," "))
                Text(if(d.history.isEmpty())"Sin serie histórica" else "Últimos cambios · del más antiguo al reciente\n"+d.history.joinToString(" → "){money(it,d.market)})
                if(d.market=="US")Estimator(d.price)
            }
            Row(Modifier.horizontalScroll(rememberScrollState())){
                if(!full)TextButton(open){Text("Detalles")}
                TextButton(save){Text(if(saved)"Quitar favorito" else "Guardar")}
                TextButton(select){Text(if(compared)"Quitar de lista" else "Comparar")}
            }
            Button({
                runCatching{browser.openUri(d.url)}.onFailure{Toast.makeText(context,"No se pudo abrir la tienda",Toast.LENGTH_LONG).show()}
            }){Text("Ver en tienda ↗")}
        }
    }
}

@Composable
fun Estimator(price:Double){
    var show by rememberSaveable{mutableStateOf(false)}
    TextButton({show=!show}){Text("Estimar importación")}
    if(show){
        val fields=listOf("Cambio Q por USD","Envío y seguro USD","DAI %","IVA %").map { label->
            var value by rememberSaveable{mutableStateOf("")}
            OutlinedTextField(value,{value=it.take(12)},label={Text(label)},singleLine=true)
            value.replace(',','.').toDoubleOrNull()
        }
        val total=runCatching{landed(price,fields[0]!!,fields[1]!!,fields[2]!!,fields[3]!!)}.getOrNull()
        Text(total?.let{"Estimado "+money(it,"GT")} ?: "Completa los cuatro valores")
        Text("Simulación sin cotización de courier, peso validado ni cargos adicionales.")
    }
}
