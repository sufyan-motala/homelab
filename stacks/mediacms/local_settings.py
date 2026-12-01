FRONTEND_HOST = "https://videos.sufyan.ca"
CSRF_TRUSTED_ORIGINS = ["https://videos.sufyan.ca"]
PORTAL_NAME = "Sufyan's Videos"

# Public viewing, no guest signups
GLOBAL_LOGIN_REQUIRED = False
REGISTER_ALLOWED = False
USERS_CAN_SELF_REGISTER = False

# Admin-only uploads & private user list
CAN_ADD_MEDIA = "advancedUser"
ALLOW_ANONYMOUS_USER_LISTING = False
