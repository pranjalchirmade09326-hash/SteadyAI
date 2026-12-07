package com.steadyai.app.session

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class AuthManager @Inject constructor(
    private val tokenStore: TokenStore,
    private val sessionManager: SessionManager
) {
    private val ioScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val _authState = MutableStateFlow<AuthState>(AuthState.Loading)
    val authState: StateFlow<AuthState> = _authState.asStateFlow()

    init {
        ioScope.launch {
            val token = tokenStore.getTokenSync()
            if (token.isNullOrBlank()) {
                sessionManager.clearSession()
                _authState.value = AuthState.Unauthenticated
            } else {
                sessionManager.setAccessToken(token)
                _authState.value = AuthState.Authenticated(tokenPreview = token.preview())
            }
        }
    }

    fun updateJwt(token: String) {
        val normalized = token.trim()
        if (normalized.isBlank()) {
            return
        }

        ioScope.launch {
            tokenStore.saveTokenSync(normalized)
            sessionManager.setAccessToken(normalized)
            _authState.value = AuthState.Authenticated(tokenPreview = normalized.preview())
        }
    }

    fun logout() {
        ioScope.launch {
            tokenStore.clearTokenSync()
            sessionManager.clearSession()
            _authState.value = AuthState.Unauthenticated
        }
    }

    private fun String.preview(): String {
        return if (length <= 12) {
            this
        } else {
            "${take(6)}...${takeLast(4)}"
        }
    }
}
