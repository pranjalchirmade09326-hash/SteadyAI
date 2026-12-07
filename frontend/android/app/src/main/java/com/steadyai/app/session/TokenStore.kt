package com.steadyai.app.session

import android.content.Context
import androidx.core.content.edit
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class TokenStore @Inject constructor(
    @ApplicationContext private val context: Context
) {
    private val securePrefs by lazy {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()

        EncryptedSharedPreferences.create(
            context,
            PREFS_FILE,
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
        )
    }

    fun getTokenSync(): String? {
        return securePrefs.getString(KEY_JWT, null)
            ?.trim()
            ?.takeIf { it.isNotEmpty() }
    }

    fun saveTokenSync(token: String) {
        val normalized = token.trim()
        if (normalized.isEmpty()) {
            return
        }
        securePrefs.edit(commit = true) {
            putString(KEY_JWT, normalized)
        }
    }

    fun clearTokenSync() {
        securePrefs.edit(commit = true) {
            remove(KEY_JWT)
        }
    }

    private companion object {
        const val PREFS_FILE = "steady_auth_secure_prefs"
        const val KEY_JWT = "jwt_token"
    }
}
