from django.contrib.auth import views as auth
from django.urls import path

from desk import views as v

urlpatterns = [
    path("login/", auth.LoginView.as_view(), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("health/", v.health),
    path("", v.today, name="today"),
    path("shifts/", v.shifts, name="shifts"),
    path("shifts/<int:pk>/", v.shift_detail, name="shift"),
    path("shifts/<int:pk>/publish/", v.shift_publish, name="shift_publish"),
    path("shifts/<int:pk>/key-people/", v.key_people, name="key_people"),
    path("shifts/<int:pk>/brief/", v.brief, name="brief"),
    path("shifts/<int:pk>/handoff/", v.handoff, name="handoff"),
    path("plans/<int:pk>/", v.plan_view, name="plan"),
    path("jobs/<int:pk>/done/", v.job_done, name="job_done"),
    path("incidents/", v.incidents, name="incidents"),
    path("incidents/new/", v.incident_new, name="incident_new"),
    path("incidents/<int:pk>/", v.incident_detail, name="incident"),
    path("incidents/<int:pk>/action/", v.incident_action, name="incident_action"),
    path("leadership/", v.leadership, name="leadership"),
    path("repeats/", v.repeats, name="repeats"),
    path("repeats/<str:code>/sop/", v.sop_write, name="sop_write"),
    path("repeats/<str:code>/ask/", v.ask_send, name="ask_send"),
    path("asks/<int:pk>/status/", v.ask_status, name="ask_status"),
    path("sops/", v.sops, name="sops"),
    path("sops/<int:pk>/", v.sop_detail, name="sop"),
    path("projects/", v.projects, name="projects"),
    path("runs/", v.runs, name="runs"),
    path("runs/book/", v.run_book, name="run_book"),
    path("people/", v.people, name="people"),
    path("activity/", v.activity, name="activity"),
]
