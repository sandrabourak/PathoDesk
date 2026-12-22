<#macro content>
    <footer class="pd-auth-footer">
        <p>${msg("pathodeskLocal")}</p>
        <p>${msg("pathodeskSynthetic")}</p>
    </footer>
    <template id="pd-auth-brand">
        <img src="${url.resourcesPath}/img/pathodesk-horizontal.svg" alt="PathoDesk" width="240">
        <p>${msg("pathodeskSubtitle")}</p>
    </template>
    <template id="pd-auth-password-help">
        <p class="pd-auth-intro">${msg("pathodeskLoginHelp")}</p>
        <div class="pd-auth-guidance">
            <p>${msg("pathodeskMfaNotice")}</p>
            <details>
                <summary>${msg("pathodeskTrouble")}</summary>
                <p>${msg("pathodeskRecovery")}</p>
            </details>
        </div>
    </template>
    <template id="pd-auth-otp-help">
        <span>${msg("pathodeskOtpTitle")}</span>
        <p id="pd-auth-otp-instructions" class="pd-auth-intro">${msg("pathodeskOtpHelp")}</p>
        <span>${msg("pathodeskVerify")}</span>
    </template>
</#macro>
