package gt.caza

import android.graphics.Bitmap
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.activity.ComponentActivity
import org.junit.*
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[34],qualifiers="w412dp-h915dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CatalogTest{
    @get:Rule val ui=createAndroidComposeRule<ComponentActivity>()
    val raw="""{"generated_at":"2026-01-01T08:00:00-06:00","total_deals":1,"deals":[{"title":"Audífonos","price":99,"url":"https://example.org/1","currency":"GTQ","region":"GT","category_label":"Audio","store":"Ejemplo","last_seen":"2026-01-01T08:00:00-06:00","available":true}]}"""
    @Test fun filter(){
        val d=parse(raw).items.single()
        Assert.assertTrue(d.matches("audifonos","GT","Audio",true,true))
        Assert.assertFalse(d.copy(stock=null).matches("","Todos","Todas",false,true))
        Assert.assertFalse(d.copy(current=false).matches("","Todos","Todas",true,false))
        Assert.assertFalse(d.matches("","US","Todas",false,false))
        Assert.assertFalse(safe("javascript:alert(1)"))
    }
    @Test fun cache(){
        val disk=Cache(File.createTempFile("feed","json"))
        disk.update(raw.toByteArray())
        Assert.assertTrue(runCatching{disk.update("{}".toByteArray())}.isFailure)
        Assert.assertEquals(parse(raw),disk.read())
    }
    @Test fun cost(){
        Assert.assertEquals(1002.54,landed(100.0,7.75,10.0,5.0,12.0),0.001)
        Assert.assertTrue(runCatching{landed(1.0,0.0,0.0,0.0,0.0)}.isFailure)
    }
    @OptIn(ExperimentalTestApi::class)
    @Test fun catalog(){
        val real=parse(File("../docs/data/deals.json").readText())
        val data=real.copy(items=real.items.take(15).map{it.copy(image=null)})
        ui.setContent{Store(data,""){}}
        ui.onNodeWithText("Cazaofertas").assertIsDisplayed()
        fun capture(name:String) = ui.runOnIdle {
            val view=ui.activity.window.decorView
            val image=Bitmap.createBitmap(view.width,view.height,Bitmap.Config.ARGB_8888)
            view.draw(android.graphics.Canvas(image))
            File("build/screen$name.png").outputStream().use{
                image.compress(Bitmap.CompressFormat.PNG,100,it)
            }
        }
        capture("Catalog")
        ui.onAllNodesWithText("Detalles")[0].performClick()
        capture("Detail")
        ui.onNodeWithText("‹ Volver").performClick()
        ui.onNodeWithText("Filtros").performClick()
        ui.onNodeWithText("Listo").performClick()
    }
}
