document.addEventListener('DOMContentLoaded', function () {
    // Loading indicator on Send OTP button
    const sendOtpForm = document.getElementById('send-otp-form');
    const sendOtpBtn = document.getElementById('btn-send-otp');
    if (sendOtpForm && sendOtpBtn) {
        sendOtpForm.addEventListener('submit', function () {
            sendOtpBtn.disabled = true;
            sendOtpBtn.innerHTML =
                '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Sending Code...';
        });
    }

    // 6-box split OTP input synced to hidden #id_otp_code
    const hiddenOtpInput = document.getElementById('id_otp_code');
    const digitBoxes = Array.from(document.querySelectorAll('.otp-digit-box'));
    if (hiddenOtpInput && digitBoxes.length === 6) {
        function syncHidden() {
            hiddenOtpInput.value = digitBoxes.map(function (b) { return b.value; }).join('');
        }

        digitBoxes[0].focus();

        digitBoxes.forEach(function (box, index) {
            box.addEventListener('input', function () {
                const clean = box.value.replace(/\D/g, '');
                if (clean.length > 1) {
                    // Handle paste/autofill into single box
                    clean.slice(0, 6).split('').forEach(function (ch, offset) {
                        if (digitBoxes[index + offset]) {
                            digitBoxes[index + offset].value = ch;
                        }
                    });
                    const nextIdx = Math.min(index + clean.length, 5);
                    digitBoxes[nextIdx].focus();
                } else {
                    box.value = clean;
                    if (clean && index < 5) {
                        digitBoxes[index + 1].focus();
                    }
                }
                syncHidden();
            });

            box.addEventListener('keydown', function (e) {
                if (e.key === 'Backspace' && !box.value && index > 0) {
                    digitBoxes[index - 1].value = '';
                    digitBoxes[index - 1].focus();
                    syncHidden();
                } else if (e.key === 'ArrowLeft' && index > 0) {
                    digitBoxes[index - 1].focus();
                } else if (e.key === 'ArrowRight' && index < 5) {
                    digitBoxes[index + 1].focus();
                }
            });

            box.addEventListener('paste', function (e) {
                e.preventDefault();
                const pasted = (e.clipboardData || window.clipboardData)
                    .getData('text')
                    .replace(/\D/g, '')
                    .slice(0, 6);
                pasted.split('').forEach(function (ch, i) {
                    if (digitBoxes[i]) digitBoxes[i].value = ch;
                });
                const focusIdx = Math.min(pasted.length, 5);
                digitBoxes[focusIdx].focus();
                syncHidden();
            });
        });

        const verifyForm = document.getElementById('verify-otp-form');
        if (verifyForm) {
            verifyForm.addEventListener('submit', function () {
                syncHidden();
            });
        }
    } else if (hiddenOtpInput) {
        hiddenOtpInput.addEventListener('input', function () {
            this.value = this.value.replace(/\D/g, '').slice(0, 6);
        });
    }

    // Resend OTP countdown timer (60s)
    const resendBtn = document.getElementById('btn-resend-otp');
    const timerBadge = document.getElementById('resend-timer-text');
    if (resendBtn && timerBadge) {
        let remaining = parseInt(resendBtn.getAttribute('data-wait-seconds') || '0', 10);

        function updateTimerDisplay() {
            if (remaining > 0) {
                resendBtn.disabled = true;
                timerBadge.textContent = 'Resend available in ' + remaining + 's';
            } else {
                resendBtn.disabled = false;
                timerBadge.textContent = 'Didn’t receive it? You can resend a new code now.';
            }
        }

        updateTimerDisplay();
        if (remaining > 0) {
            const interval = window.setInterval(function () {
                remaining -= 1;
                updateTimerDisplay();
                if (remaining <= 0) {
                    window.clearInterval(interval);
                }
            }, 1000);
        }
    }
});
