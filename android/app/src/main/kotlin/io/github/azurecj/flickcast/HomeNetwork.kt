package io.github.azurecj.flickcast

import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Handler
import android.os.Looper
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.net.Inet4Address

/**
 * Keeps State.home up to date.
 *
 * The Wi-Fi name would need the location permission, and Location switched on all the time. The
 * addresses tell home from other networks well enough: the laptop's address must be on this
 * Wi-Fi, and the router must be the one where the laptop first proved itself. On top of that,
 * [Laptop] asks for that proof on every new connection before it sends the token.
 */
class HomeNetwork(private val app: App) {
    private val networks = LinkedHashMap<Network, LinkProperties>()

    fun watch() {
        val request = NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build()
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onLinkPropertiesChanged(network: Network, properties: LinkProperties) {
                networks[network] = properties
                update()
            }

            override fun onLost(network: Network) {
                networks.remove(network)
                update()
            }
        }
        app.getSystemService(ConnectivityManager::class.java)
            .registerNetworkCallback(request, callback, Handler(Looper.getMainLooper()))
        app.scope.launch { app.state.map { it.pairing }.distinctUntilChanged().collect { update() } }
    }

    private fun update() {
        val pairing = app.state.value.pairing
        app.state.update { it.copy(onWifi = networks.isNotEmpty()) }
        val home = pairing?.let { networks.firstNotNullOfOrNull { (network, about) -> match(it, network, about) } }
        val before = app.state.value.home
        if (home == before) return
        app.state.update { it.copy(home = home, check = null) }
        if ((home == null) != (before == null)) app.note(if (home != null) "On home Wi-Fi" else "Left home Wi-Fi")
    }

    private fun match(pairing: Pairing, network: Network, about: LinkProperties): Home? {
        val gateway = about.routes
            .firstOrNull { it.isDefaultRoute && it.gateway is Inet4Address }?.gateway?.hostAddress
        if (pairing.gateway != null && pairing.gateway != gateway) return null
        val mine = about.linkAddresses.firstOrNull {
            it.address is Inet4Address && sameSubnet(it.address.hostAddress.orEmpty(), pairing.laptopIp, it.prefixLength)
        } ?: return null
        return Home(network, mine.address.hostAddress.orEmpty(), gateway)
    }
}
