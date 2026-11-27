from django.urls import path

from . import views

urlpatterns = [
    path("signin/", views.signin, name="signin"),
    path("signin/callback/", views.signin_callback, name="signin_callback"),
    path("signout/", views.signout, name="signout"),
    path("roster/refresh/", views.roster_refresh, name="roster_refresh"),
]
