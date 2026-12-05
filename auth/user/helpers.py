from .models import CustomUser  
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from django.core.cache import cache
import logging
import time
from django.conf import settings

logger = logging.getLogger(__name__)

def delete_user_by_username(username):

    try:

        user = CustomUser.objects.get(username=username)
        
        user.delete()
        print(f"User {username} deleted successfully.")


    except CustomUser.DoesNotExist:

        print(f"User {username} not found.")


    except Exception as e:

        print(f"Error deleting user: {e}")



def update_user_details(
    username,
    new_mobile_no=None,       
    new_email=None,           
    new_first_name=None,      
    new_last_name=None,       
    new_password=None         
):
    try:
    
        user = CustomUser.objects.get(username=username)

        if new_mobile_no:
            user.phone_number = new_mobile_no
        if new_email:
            user.email = new_email
        if new_first_name:
            user.first_name = new_first_name
        if new_last_name:
            user.last_name = new_last_name
        if new_password:
            user.set_password(new_password)  

        user.save()
        return True  

    except CustomUser.DoesNotExist:

        print(f"User {username} not found.")
        return False

    except Exception as e:

        print(f"Error updating user details: {e}")
        return False


def blacklist_access_token(raw_or_token) -> bool:
    """Revokes a JWT access token in Redis until its natural expiry."""
    from rest_framework_simplejwt.tokens import AccessToken
    try:
        token = raw_or_token if isinstance(raw_or_token, AccessToken) else AccessToken(raw_or_token)
        jti = token.get('jti')
        exp = int(token.get('exp', 0))
        remaining = max(1, exp - int(time.time()))
        if jti:
            cache.set(f"blacklisted_token_{jti}", "1", timeout=remaining)
            return True
    except Exception as exc:
        logger.warning("Failed to blacklist access token: %s", exc)
    return False


def revoke_all_user_tokens(user_id: int) -> None:
    """Invalidates all access/refresh tokens issued before now for a user (e.g., on password reset or deactivation)."""
    ttl = int(getattr(settings, 'SESSION_ABSOLUTE_TIMEOUT_SECONDS', 28800))
    cache.set(f"user_revoked_before_{user_id}", int(time.time()), timeout=ttl)


class RedisBlacklistJWTAuthentication(JWTAuthentication):
    def get_validated_token(self, raw_token):
        validated_token = super().get_validated_token(raw_token)
        jti = validated_token.get('jti')
        user_id = validated_token.get('user_id')
        iat = int(validated_token.get('iat', 0))

        try:
            if jti and cache.get(f"blacklisted_token_{jti}"):
                raise InvalidToken("Token has been revoked.")

            if user_id:
                revoked_before = cache.get(f"user_revoked_before_{user_id}")
                if revoked_before and iat <= int(revoked_before):
                    raise InvalidToken("Session has been revoked. Please sign in again.")

                # Idle session timeout check
                idle_limit = int(getattr(settings, 'SESSION_IDLE_TIMEOUT_SECONDS', 1800))
                last_seen_key = f"user_last_activity_{user_id}"
                last_seen = cache.get(last_seen_key)
                now = int(time.time())
                if last_seen is not None and (now - int(last_seen)) > idle_limit:
                    raise InvalidToken("Session expired due to inactivity.")
                cache.set(last_seen_key, now, timeout=idle_limit)
        except InvalidToken:
            raise
        except Exception as exc:
            # Fail-closed if Redis is unreachable so revoked tokens are never accepted
            logger.error("Token revocation check failed (Redis error): %s", exc)
            raise InvalidToken("Unable to verify session state.")

        return validated_token